"""Real-time hotel operations engine connected to the CBIT assessment API."""

import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from api_client import ApiError, HotelApiClient, NoDayRunningError
from hotel import (
    analyze_message,
    analyze_notice,
    parse_booking_requirements,
    parse_hotel_minutes,
    select_best_room,
    select_rooms_to_clean,
)
from models import Booking, GuestMessage, NoticeRecord, OperationStats, RepairJob, Room

logger = logging.getLogger("hotel.simulation")


class HotelOperationsEngine:
    """Runs the hotel business day via polling events and dispatching API actions."""

    MAX_CLEANERS = 2
    MAX_REPAIR_WORKERS = 1
    GUEST_MAX_WAIT_MINUTES = 30

    def __init__(
        self,
        api_client: HotelApiClient,
        poll_interval: Optional[float] = None,
        notices_log_path: Optional[Path] = None,
    ) -> None:
        self.api = api_client
        if poll_interval is None:
            poll_interval = float(os.getenv("HOTEL_POLL_INTERVAL_SECONDS", "1.5"))
        self.poll_interval = max(0.5, poll_interval)

        self.notices_log_path = notices_log_path or Path("logs/notices.log")
        self.rooms: Dict[int, Room] = {}
        self.bookings: Dict[str, Booking] = {}
        self.messages: Dict[str, GuestMessage] = {}
        self.replied_message_ids: Set[str] = set()
        self.seen_event_ids: Set[str] = set()
        self.waiting_booking_ids: List[str] = []
        self.pending_message_ids: List[str] = []
        self.repair_queue: List[RepairJob] = []
        self.notices: List[NoticeRecord] = []

        self.after_event_id: int = 0
        self.current_hotel_time: str = "06:00"
        self.current_hotel_min: int = 360
        self.stats = OperationStats()

        self._last_rooms_sync: float = 0.0
        self._last_bookings_sync: float = 0.0
        self._repair_busy_until: float = 0.0

    # ------------------------------------------------------------------
    # State Synchronization Helpers
    # ------------------------------------------------------------------
    def _update_hotel_clock(self, payload: Dict[str, Any]) -> None:
        """Update current hotel_time from any API response."""
        ht = payload.get("hotel_time")
        if ht:
            self.current_hotel_time = str(ht)
            parsed = parse_hotel_minutes(self.current_hotel_time)
            if parsed is not None:
                self.current_hotel_min = parsed

    @staticmethod
    def _is_day_finished(status_payload: Dict[str, Any]) -> bool:
        """Check all reasonable status keys for day completion."""
        for key in ("finished", "day_finished", "is_finished", "done"):
            if key in status_payload and bool(status_payload[key]):
                return True
        status_val = str(status_payload.get("status", "")).lower()
        return status_val in ("finished", "completed", "ended", "closed", "done")

    def sync_rooms(self) -> None:
        """Fetch GET /rooms and merge into local Room objects without losing flags."""
        try:
            resp = self.api.get_rooms()
            self.stats.api_success += 1
        except ApiError as exc:
            self.stats.record_error(f"sync_rooms failed: {exc}")
            logger.error("Failed to sync rooms: %s", exc)
            return

        self._update_hotel_clock(resp)
        raw_rooms = resp.get("rooms")
        if not isinstance(raw_rooms, list):
            self.stats.record_error(f"GET /rooms missing 'rooms' list: {resp}")
            logger.error("Unexpected GET /rooms payload: %s", resp)
            return

        for item in raw_rooms:
            try:
                fresh = Room.from_api(item)
            except (ValueError, TypeError) as exc:
                self.stats.record_error(f"Invalid room item {item}: {exc}")
                logger.warning("Skipping invalid room item: %s", exc)
                continue

            existing = self.rooms.get(fresh.room)
            if existing is None:
                if not fresh.clean:
                    fresh.dirty_since_min = self.current_hotel_min
                self.rooms[fresh.room] = fresh
            else:
                existing.occupied_by = fresh.occupied_by
                existing.clean = fresh.clean
                existing.cleaner_inside = fresh.cleaner_inside
                if fresh.clean and not fresh.cleaner_inside:
                    existing.cleaning_dispatched = False
                    existing.dirty_since_min = None
                elif not fresh.clean and existing.dirty_since_min is None:
                    existing.dirty_since_min = self.current_hotel_min

        self._last_rooms_sync = time.monotonic()

    def sync_bookings(self, initial: bool = False) -> None:
        """Fetch all pages of GET /bookings and merge safely (events remain fresher between hourly updates)."""
        page = 1
        total_pages = 1
        all_items: List[Dict[str, Any]] = []

        while page <= total_pages:
            try:
                resp = self.api.get_bookings(page=page)
                self.stats.api_success += 1
            except ApiError as exc:
                self.stats.record_error(f"sync_bookings(page={page}) failed: {exc}")
                logger.error("Failed to sync bookings page %d: %s", page, exc)
                return

            self._update_hotel_clock(resp)
            raw_bookings = resp.get("bookings")
            if not isinstance(raw_bookings, list):
                self.stats.record_error(f"GET /bookings missing 'bookings' list: {resp}")
                logger.error("Unexpected GET /bookings payload: %s", resp)
                return

            all_items.extend(raw_bookings)
            try:
                total_pages = max(1, int(resp.get("pages", 1)))
            except (TypeError, ValueError):
                total_pages = 1
            page += 1

        for item in all_items:
            try:
                fresh = Booking.from_api(item)
            except (ValueError, TypeError) as exc:
                self.stats.record_error(f"Invalid booking item {item}: {exc}")
                logger.warning("Skipping invalid booking item: %s", exc)
                continue

            if fresh.status in ("in_house", "arrived", "checked_in", "staying"):
                fresh.arrived = True
                fresh.arrived_at_min = self.current_hotel_min
            elif fresh.status in ("checked_out", "completed"):
                fresh.checked_out = True

            existing = self.bookings.get(fresh.booking_id)
            if existing is None:
                self.bookings[fresh.booking_id] = fresh
                if initial and fresh.arrived and fresh.room is None and fresh.status != "cancelled":
                    self._queue_waiting_booking(fresh.booking_id)
            elif initial:
                # Only overwrite cleanly on initial load; later, events take precedence
                self.bookings[fresh.booking_id] = fresh

        if initial:
            # Reconcile real-time occupied rooms onto bookings (since GET /bookings is hourly)
            for room in self.rooms.values():
                if room.occupied_by is not None:
                    occ_bid = str(room.occupied_by)
                    if occ_bid in self.bookings and self.bookings[occ_bid].room is None:
                        self.bookings[occ_bid].room = room.room
                        self.bookings[occ_bid].arrived = True

        self._last_bookings_sync = time.monotonic()

    def _queue_waiting_booking(self, booking_id: str) -> None:
        if booking_id not in self.waiting_booking_ids:
            self.waiting_booking_ids.append(booking_id)

    def _reserved_rooms(self) -> Set[int]:
        """Return rooms currently held by active, non-cancelled, non-checked-out bookings."""
        reserved: Set[int] = set()
        for b in self.bookings.values():
            if b.room is not None and not b.checked_out and b.status not in ("cancelled", "checked_out"):
                reserved.add(b.room)
        return reserved

    # ------------------------------------------------------------------
    # Event Polling & Processing
    # ------------------------------------------------------------------
    def poll_events(self) -> int:
        """Fetch all newer events from GET /events?after=... and process them in order."""
        processed_count = 0
        while True:
            try:
                resp = self.api.get_events(after=self.after_event_id)
                self.stats.api_success += 1
            except ApiError as exc:
                self.stats.record_error(f"poll_events failed: {exc}")
                logger.error("Failed to fetch events: %s", exc)
                break

            self._update_hotel_clock(resp)
            events = resp.get("events")
            if not isinstance(events, list):
                self.stats.record_error(f"GET /events missing 'events' list: {resp}")
                logger.error("Unexpected GET /events payload: %s", resp)
                break

            for ev in events:
                if not isinstance(ev, dict):
                    continue
                ev_id = str(ev.get("event_id", ""))
                if ev_id and ev_id in self.seen_event_ids:
                    continue
                if ev_id:
                    self.seen_event_ids.add(ev_id)
                self._handle_event(ev)
                processed_count += 1

            next_cursor = resp.get("next")
            if next_cursor is None:
                break
            try:
                next_val = int(next_cursor)
            except (TypeError, ValueError):
                break

            if next_val <= self.after_event_id or not events:
                self.after_event_id = max(self.after_event_id, next_val)
                break
            self.after_event_id = next_val

        return processed_count

    def _handle_event(self, event: Dict[str, Any]) -> None:
        """Process a single event from GET /events."""
        ev_type = str(event.get("type", "")).strip()
        occurred_at = str(event.get("occurred_at") or self.current_hotel_time)
        ev_min = parse_hotel_minutes(occurred_at) or self.current_hotel_min
        data = event.get("data")
        if not isinstance(data, dict):
            data = {}

        logger.info("EVENT [%s] (%s): %s", occurred_at, ev_type, data)

        if ev_type == "booking.created":
            payload = data.get("booking") if isinstance(data.get("booking"), dict) else data
            try:
                booking = Booking.from_api(payload)
                self.bookings[booking.booking_id] = booking
            except (ValueError, TypeError) as exc:
                self.stats.record_error(f"Invalid booking.created event {data}: {exc}")
                logger.error("Failed parsing booking.created: %s", exc)

        elif ev_type == "booking.changed":
            booking_id = str(data.get("booking_id", ""))
            changes = data.get("changes") if isinstance(data.get("changes"), dict) else data
            booking = self.bookings.get(booking_id)
            if booking is None:
                # Create from partial event data if we haven't seen the booking yet
                try:
                    merged = dict(changes)
                    merged["booking_id"] = booking_id
                    booking = Booking.from_api(merged)
                    self.bookings[booking_id] = booking
                except (ValueError, TypeError) as exc:
                    self.stats.record_error(f"Invalid booking.changed event {data}: {exc}")
                    return
            else:
                self._apply_booking_changes(booking, changes)

            # Check if an already-arrived guest's room became unsuitable
            if booking.arrived and not booking.checked_out and booking.room is not None:
                if not self._current_room_still_suitable(booking):
                    logger.warning(
                        "Booking %s changed and Room %s is no longer suitable; relocating.",
                        booking.booking_id,
                        booking.room,
                    )
                    self._queue_waiting_booking(booking.booking_id)

        elif ev_type == "booking.cancelled":
            booking_id = str(data.get("booking_id", ""))
            booking = self.bookings.get(booking_id)
            if booking is not None:
                booking.status = "cancelled"
                booking.arrived = False
                if booking.room is not None and booking.room in self.rooms:
                    if self.rooms[booking.room].occupied_by == booking_id:
                        self.rooms[booking.room].occupied_by = None
                booking.room = None
            if booking_id in self.waiting_booking_ids:
                self.waiting_booking_ids.remove(booking_id)

        elif ev_type == "guest.arrived":
            booking_id = str(data.get("booking_id", ""))
            booking = self.bookings.get(booking_id)
            if booking is None:
                # Fallback: refresh bookings if arrival arrives before booking was cached
                self.sync_bookings()
                booking = self.bookings.get(booking_id)
            if booking is None:
                booking = Booking(booking_id=booking_id)
                self.bookings[booking_id] = booking

            booking.arrived = True
            booking.status = "arrived"
            booking.arrived_at_min = ev_min

            if booking.room is None or not self._current_room_still_suitable(booking):
                self._queue_waiting_booking(booking_id)

        elif ev_type == "guest.checked_out":
            booking_id = str(data.get("booking_id", ""))
            room_val = data.get("room")
            booking = self.bookings.get(booking_id)
            if room_val is None and booking is not None:
                room_val = booking.room

            if booking is not None:
                booking.checked_out = True
                booking.status = "checked_out"
                booking.room = None
            if booking_id in self.waiting_booking_ids:
                self.waiting_booking_ids.remove(booking_id)

            if room_val is not None:
                room_no = int(room_val)
                room = self.rooms.get(room_no)
                if room is not None:
                    room.occupied_by = None
                    room.clean = False
                    room.dirty_since_min = ev_min

        elif ev_type == "message.received":
            msg_id = str(data.get("message_id", ""))
            booking_id = str(data.get("booking_id", ""))
            text = str(data.get("text", ""))
            if not msg_id:
                self.stats.record_error(f"message.received missing message_id: {data}")
                return
            if msg_id not in self.messages:
                self.messages[msg_id] = GuestMessage(
                    message_id=msg_id,
                    booking_id=booking_id,
                    text=text,
                    occurred_at=occurred_at,
                    received_at_min=ev_min,
                )
                self.pending_message_ids.append(msg_id)

        elif ev_type == "cleaning.finished":
            if "room" in data:
                room_no = int(data["room"])
                room = self.rooms.get(room_no)
                if room is not None:
                    room.clean = True
                    room.cleaner_inside = False
                    room.cleaning_dispatched = False
                    room.cleaning_dispatched_at_min = None
                    room.dirty_since_min = None

        elif ev_type == "repair.finished":
            if "room" in data:
                room_no = int(data["room"])
                self._repair_busy_until = 0.0
                self.repair_queue = [j for j in self.repair_queue if j.room != room_no]
                room = self.rooms.get(room_no)
                if room is not None:
                    room.repair_needed = False
                    room.repair_in_progress = False
                    room.repair_dispatched_at_min = None
                    if room.out_of_service and "repair" in room.out_of_service_reason:
                        room.out_of_service = False
                        room.out_of_service_reason = ""

        elif ev_type == "notice":
            notice_text = str(data.get("text", ""))
            ev_id = str(event.get("event_id", ""))
            self._handle_notice(ev_id, occurred_at, notice_text, ev_min)

    @staticmethod
    def _apply_booking_changes(booking: Booking, changes: Dict[str, Any]) -> None:
        """Apply partial updates from a booking.changed event."""
        if "guest" in changes and changes["guest"] is not None:
            booking.guest = str(changes["guest"])
        if "room_type" in changes and changes["room_type"] is not None:
            booking.room_type = str(changes["room_type"]).lower()
        if "children" in changes and changes["children"] is not None:
            booking.children = int(changes["children"])
        if "step_free" in changes and changes["step_free"] is not None:
            booking.step_free = bool(changes["step_free"])
        if "nights" in changes and changes["nights"] is not None:
            booking.nights = int(changes["nights"])
        if "comment" in changes and changes["comment"] is not None:
            booking.comment = str(changes["comment"])
        if "arrival_time" in changes:
            booking.arrival_time = changes["arrival_time"]
        if "checkout_due" in changes:
            booking.checkout_due = changes["checkout_due"]
        if "status" in changes and changes["status"] is not None:
            booking.status = str(changes["status"]).lower()
        if "room" in changes:
            booking.room = int(changes["room"]) if changes["room"] is not None else None

    def _current_room_still_suitable(self, booking: Booking) -> bool:
        """Verify an assigned room still meets booking/comment/service constraints."""
        if booking.room is None or booking.room not in self.rooms:
            return False
        room = self.rooms[booking.room]
        if room.out_of_service:
            return False
        req = parse_booking_requirements(booking)
        from models import ROOM_SIZE_RANK

        if ROOM_SIZE_RANK.get(room.type, 0) < req.min_rank:
            return False
        if req.require_floor_1 and room.floor != 1:
            return False
        return True

    # ------------------------------------------------------------------
    # Operational Action Dispatchers
    # ------------------------------------------------------------------
    def _process_messages(self) -> None:
        """Reply to pending guest messages (safety first), and queue repairs if needed."""
        if not self.pending_message_ids:
            return

        # Prioritize safety messages first
        analyzed: List[tuple] = []
        for msg_id in list(self.pending_message_ids):
            if msg_id in self.replied_message_ids:
                self.pending_message_ids.remove(msg_id)
                continue
            msg = self.messages[msg_id]
            booking = self.bookings.get(msg.booking_id)
            guest_room = booking.room if booking else None
            analysis = analyze_message(msg.text, guest_room=guest_room)
            analyzed.append((not analysis.urgent_safety, msg, analysis, booking))

        analyzed.sort(key=lambda item: item[0])

        for _, msg, analysis, booking in analyzed:
            try:
                self.api.reply_message(
                    message_id=msg.message_id,
                    text=analysis.reply_text,
                    topics=analysis.topics,
                    escalate=analysis.escalate,
                )
                self.stats.api_success += 1
                self.stats.messages_replied += 1
                msg.replied = True
                msg.topics = analysis.topics
                msg.escalate = analysis.escalate
                self.replied_message_ids.add(msg.message_id)
                if msg.message_id in self.pending_message_ids:
                    self.pending_message_ids.remove(msg.message_id)
                logger.info(
                    "Replied to message %s (booking=%s, topics=%s, escalate=%s)",
                    msg.message_id,
                    msg.booking_id,
                    analysis.topics,
                    analysis.escalate,
                )
            except ApiError as exc:
                self.stats.record_error(f"reply_message({msg.message_id}) failed: {exc}")
                logger.error("Failed replying to message %s: %s", msg.message_id, exc)
                # Do not retry endlessly if server rejected with 400/409 (e.g., already replied)
                if exc.status_code in (400, 404, 409):
                    self.replied_message_ids.add(msg.message_id)
                    if msg.message_id in self.pending_message_ids:
                        self.pending_message_ids.remove(msg.message_id)
                continue

            # Queue room repair if something in the room is broken
            target_room = analysis.mentioned_room
            if analysis.needs_repair and target_room in self.rooms:
                self._queue_repair(
                    room_no=target_room,
                    reason=msg.text,
                    urgent=analysis.urgent_safety,
                )
                if analysis.severe_uninhabitable and booking and booking.room == target_room:
                    self.rooms[target_room].out_of_service = True
                    self.rooms[target_room].out_of_service_reason = "severe repair"
                    self._queue_waiting_booking(booking.booking_id)

    def _queue_repair(self, room_no: int, reason: str, urgent: bool = False) -> None:
        """Add a room to the repair queue if not already queued or under repair."""
        room = self.rooms.get(room_no)
        if room is None:
            return
        if room.repair_in_progress or any(j.room == room_no for j in self.repair_queue):
            return
        room.repair_needed = True
        self.repair_queue.append(
            RepairJob(
                room=room_no,
                reason=reason,
                urgent=urgent,
                requested_at_min=self.current_hotel_min,
            )
        )
        logger.info("Queued repair for Room %d (urgent=%s)", room_no, urgent)

    def _process_arrivals_and_relocations(self) -> None:
        """Assign clean, free, suitable rooms to waiting or relocated guests."""
        if not self.waiting_booking_ids:
            return

        # Sort by step_free first, then longest waiting
        def wait_priority(bid: str) -> tuple:
            b = self.bookings.get(bid)
            if b is None:
                return (1, 0)
            req = parse_booking_requirements(b)
            return (0 if req.require_floor_1 else 1, b.arrived_at_min or self.current_hotel_min)

        self.waiting_booking_ids.sort(key=wait_priority)
        reserved = self._reserved_rooms()

        for booking_id in list(self.waiting_booking_ids):
            booking = self.bookings.get(booking_id)
            if booking is None or booking.status == "cancelled" or booking.checked_out:
                self.waiting_booking_ids.remove(booking_id)
                continue

            # Check if guest waited past 30 hotel minutes (log warning, still try if active)
            waited = (
                (self.current_hotel_min - booking.arrived_at_min)
                if booking.arrived_at_min is not None
                else 0
            )
            allow_soft_fallback = waited >= 15

            # Temporarily exclude guest's own unsuitable room from reserved so they can move
            other_reserved = set(reserved)
            if booking.room is not None:
                other_reserved.discard(booking.room)

            chosen = select_best_room(
                booking=booking,
                rooms=self.rooms,
                reserved_rooms=other_reserved,
                allow_soft_fallback=allow_soft_fallback,
            )
            if chosen is None and parse_booking_requirements(booking).require_floor_1:
                if self._try_free_floor_1_for_guest(booking, other_reserved):
                    self.sync_rooms()
                    reserved = self._reserved_rooms()
                    other_reserved = set(reserved)
                    if booking.room is not None:
                        other_reserved.discard(booking.room)
                    chosen = select_best_room(
                        booking=booking,
                        rooms=self.rooms,
                        reserved_rooms=other_reserved,
                        allow_soft_fallback=allow_soft_fallback,
                    )

            if chosen is None:
                if waited >= self.GUEST_MAX_WAIT_MINUTES:
                    logger.warning(
                        "Booking %s (%s) has waited %d min with no suitable clean room!",
                        booking_id,
                        booking.guest,
                        waited,
                    )
                continue

            try:
                resp = self.api.assign_room(booking_id, chosen.room)
                self._update_hotel_clock(resp)
                self.stats.api_success += 1
                self.stats.rooms_assigned += 1

                # Free old room locally if this was a move
                if booking.room is not None and booking.room in self.rooms:
                    old_room = self.rooms[booking.room]
                    if old_room.occupied_by == booking_id:
                        old_room.occupied_by = None
                        old_room.clean = False
                        old_room.dirty_since_min = self.current_hotel_min

                booking.room = chosen.room
                chosen.occupied_by = booking_id
                reserved.add(chosen.room)
                self.waiting_booking_ids.remove(booking_id)
                logger.info(
                    "Assigned Booking %s (%s, type=%s, step_free=%s) -> Room %d (%s)",
                    booking_id,
                    booking.guest,
                    booking.room_type,
                    booking.step_free,
                    chosen.room,
                    chosen.type,
                )
            except ApiError as exc:
                self.stats.record_error(f"assign_room({booking_id}, {chosen.room}) failed: {exc}")
                logger.error("Failed assigning Room %d to %s: %s", chosen.room, booking_id, exc)
                # Refresh rooms on failure in case server state changed
                self.sync_rooms()

    def _process_cleaning(self) -> None:
        """Dispatch up to 2 cleaners to dirty, unoccupied rooms."""
        waiting_bookings = [
            self.bookings[bid] for bid in self.waiting_booking_ids if bid in self.bookings
        ]
        reserved = self._reserved_rooms()

        # Filter out rooms held by active reservations just in case
        safe_rooms = {
            rn: r for rn, r in self.rooms.items() if rn not in reserved
        }
        to_clean = select_rooms_to_clean(safe_rooms, waiting_bookings, max_cleaners=self.MAX_CLEANERS)
        for room in to_clean:
            try:
                resp = self.api.clean_room(room.room)
                self._update_hotel_clock(resp)
                self.stats.api_success += 1
                self.stats.cleanings_started += 1
                room.cleaning_dispatched = True
                room.cleaner_inside = True
                room.cleaning_dispatched_at_min = self.current_hotel_min
                logger.info("Dispatched cleaner to Room %d", room.room)
            except ApiError as exc:
                self.stats.record_error(f"clean_room({room.room}) failed: {exc}")
                logger.error("Failed dispatching cleaner to Room %d: %s", room.room, exc)
                if exc.status_code in (400, 409):
                    self.sync_rooms()
                break

    def _process_repairs(self) -> None:
        """Dispatch the single repair person to the highest-priority repair job."""
        if not self.repair_queue:
            return
        if time.monotonic() < self._repair_busy_until:
            return
        if any(r.repair_in_progress for r in self.rooms.values()):
            return

        self.repair_queue.sort(key=lambda j: (not j.urgent, j.requested_at_min or 0))
        job = self.repair_queue[0]
        room = self.rooms.get(job.room)
        if room is None:
            self.repair_queue.pop(0)
            return

        try:
            resp = self.api.repair_room(job.room)
            self._update_hotel_clock(resp)
            self.stats.api_success += 1
            self.stats.repairs_started += 1
            room.repair_in_progress = True
            room.repair_dispatched_at_min = self.current_hotel_min
            self.repair_queue.pop(0)
            logger.info("Dispatched repair person to Room %d (urgent=%s)", job.room, job.urgent)
        except ApiError as exc:
            self.stats.record_error(f"repair_room({job.room}) failed: {exc}")
            logger.error("Failed dispatching repair to Room %d: %s", job.room, exc)
            if exc.status_code == 409 and "busy" in str(exc).lower():
                # Wait briefly for repair.finished rather than dropping a pending repair job
                self._repair_busy_until = time.monotonic() + 8.0
            elif exc.status_code in (400, 404, 409):
                self.repair_queue.pop(0)

    def _handle_notice(self, event_id: str, occurred_at: str, text: str, ev_min: int) -> None:
        """Log management notice loudly and apply safe automated mitigations."""
        self.stats.notices_received += 1
        plan = analyze_notice(text)

        banner = (
            "\n"
            + "=" * 70
            + f"\n[MANAGEMENT NOTICE @ {occurred_at}] (event_id={event_id})\n"
            + f"{text}\n"
            + f"Parsed plan: {plan.notes or ['Manual review recommended']}\n"
            + "=" * 70
        )
        logger.warning(banner)

        # Persist notice to logs/notices.log for easy operator inspection
        try:
            self.notices_log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.notices_log_path.open("a", encoding="utf-8") as fh:
                fh.write(banner + "\n")
        except OSError as exc:
            logger.warning("Could not write notices log: %s", exc)

        affected_rooms: Set[int] = set(plan.closed_rooms)
        for r in self.rooms.values():
            if r.floor in plan.closed_floors:
                affected_rooms.add(r.room)

        actions_taken: List[str] = []
        for room_no in sorted(affected_rooms):
            room = self.rooms.get(room_no)
            if room is not None:
                room.out_of_service = True
                room.out_of_service_until_min = plan.closed_until_min
                room.out_of_service_reason = "notice closure"
                actions_taken.append(f"blocked room {room_no}")

        if plan.move_guests_out and affected_rooms:
            for booking in self.bookings.values():
                if (
                    booking.room in affected_rooms
                    and not booking.checked_out
                    and booking.status != "cancelled"
                ):
                    self._queue_waiting_booking(booking.booking_id)
                    actions_taken.append(f"queued relocation for {booking.booking_id}")

        for room_no in sorted(plan.rooms_to_repair):
            self._queue_repair(room_no, reason=f"Notice: {text}", urgent=True)
            actions_taken.append(f"queued repair {room_no}")

        for room_no in sorted(plan.rooms_to_clean):
            room = self.rooms.get(room_no)
            if room is not None and room.occupied_by is None:
                room.clean = False
                room.dirty_since_min = ev_min
                actions_taken.append(f"marked dirty for cleaning {room_no}")

        self.notices.append(
            NoticeRecord(
                event_id=event_id,
                occurred_at=occurred_at,
                text=text,
                handled=bool(actions_taken),
                action_summary=", ".join(actions_taken) if actions_taken else "logged for review",
            )
        )

    def _try_free_floor_1_for_guest(self, needy_booking: Booking, reserved_rooms: Set[int]) -> bool:
        """Last-resort rescue: relocate a non-step-free guest off Floor 1 to save a wheelchair/step-free guest."""
        from models import ROOM_SIZE_RANK

        needy_req = parse_booking_requirements(needy_booking)
        for room_no in sorted(self.rooms.keys()):
            room = self.rooms[room_no]
            if room.floor != 1 or room.out_of_service:
                continue
            if ROOM_SIZE_RANK.get(room.type, 0) < needy_req.min_rank:
                continue
            if room.occupied_by is None:
                continue

            occupant_bid = str(room.occupied_by)
            occupant = self.bookings.get(occupant_bid)
            if occupant is None or occupant.checked_out or occupant.status == "cancelled":
                continue
            if parse_booking_requirements(occupant).require_floor_1:
                continue

            # Find a clean free non-Floor-1 room for the current Floor-1 occupant
            alt_rooms = {
                rn: r
                for rn, r in self.rooms.items()
                if r.floor >= 2
            }
            replacement = select_best_room(
                booking=occupant,
                rooms=alt_rooms,
                reserved_rooms=reserved_rooms,
                allow_soft_fallback=True,
            )
            if replacement is None:
                continue

            try:
                resp = self.api.assign_room(occupant_bid, replacement.room)
                self._update_hotel_clock(resp)
                self.stats.api_success += 1
                self.stats.rooms_assigned += 1
                occupant.room = replacement.room
                room.occupied_by = None
                replacement.occupied_by = occupant_bid
                logger.warning(
                    "Floor-1 rescue: moved %s (%s) from Room %d -> Room %d to accommodate %s",
                    occupant_bid,
                    occupant.guest,
                    room_no,
                    replacement.room,
                    needy_booking.guest,
                )
                return True
            except ApiError as exc:
                self.stats.record_error(f"floor1_rescue assign({occupant_bid}, {replacement.room}) failed: {exc}")
                return False
        return False

    def _reopen_expired_notice_rooms(self) -> None:
        """Reopen rooms blocked by a temporary notice window once the deadline + duration passes."""
        for room in self.rooms.values():
            if (
                room.out_of_service
                and room.out_of_service_until_min is not None
                and self.current_hotel_min >= room.out_of_service_until_min
                and room.clean
                and not room.cleaner_inside
                and not room.repair_needed
                and not room.repair_in_progress
            ):
                room.out_of_service = False
                room.out_of_service_until_min = None
                room.out_of_service_reason = ""
                logger.info("Room %d reopened after temporary notice window ended.", room.room)

    # ------------------------------------------------------------------
    # Main Simulation Loop
    # ------------------------------------------------------------------
    def wait_until_day_starts(self, check_interval: float = 3.0) -> Dict[str, Any]:
        """Wait cleanly if GET /status returns 409 or still shows a previous finished day."""
        notified = False
        while True:
            try:
                status = self.api.get_status()
                self.stats.api_success += 1
                self._update_hotel_clock(status)
                if self._is_day_finished(status):
                    if not notified:
                        logger.info("Previous hotel day is finished. Waiting for a new hotel day to start...")
                        notified = True
                    time.sleep(check_interval)
                    continue
                return status
            except NoDayRunningError as exc:
                if not notified:
                    logger.info("%s Waiting for hotel day to start...", exc)
                    notified = True
                time.sleep(check_interval)

    def run_step(self) -> bool:
        """Execute one full polling + decision cycle. Return True if day is finished."""
        try:
            status = self.api.get_status()
            self.stats.api_success += 1
            self._update_hotel_clock(status)
            if self._is_day_finished(status):
                return True
        except NoDayRunningError:
            logger.info("Hotel day ended or no longer running (HTTP 409).")
            return True
        except ApiError as exc:
            if exc.status_code == 410:
                logger.info("Hotel day is over (HTTP 410).")
                return True
            self.stats.record_error(f"get_status failed: {exc}")
            logger.error("Error checking status: %s", exc)

        self.poll_events()

        now = time.monotonic()
        if now - self._last_rooms_sync >= 6.0:
            self.sync_rooms()
        if now - self._last_bookings_sync >= 30.0:
            self.sync_bookings(initial=False)

        self._reopen_expired_notice_rooms()
        self._process_arrivals_and_relocations()
        self._process_messages()
        self._process_cleaning()
        self._process_repairs()
        return False

    def run(self, max_cycles: Optional[int] = None) -> OperationStats:
        """Run the hotel simulation loop until the hotel day completes."""
        logger.info("Starting CBIT Hotel Operations Runner...")
        initial_status = self.wait_until_day_starts()
        if self._is_day_finished(initial_status):
            logger.info("Hotel day is already finished.")
            return self.stats

        self.sync_rooms()
        self.sync_bookings(initial=True)

        cycles = 0
        try:
            while True:
                finished = self.run_step()
                cycles += 1
                if finished:
                    break
                if max_cycles is not None and cycles >= max_cycles:
                    break
                time.sleep(self.poll_interval)
        except KeyboardInterrupt:
            logger.info("Runner stopped manually by user (Ctrl+C).")

        self.print_summary()
        return self.stats

    def print_summary(self) -> None:
        """Print final operational and error summary."""
        logger.info("=== HOTEL DAY SUMMARY (hotel_time=%s) ===", self.current_hotel_time)
        logger.info(
            "API Success: %d | API Failures: %d",
            self.stats.api_success,
            self.stats.api_failures,
        )
        logger.info(
            "Assigned: %d | Cleanings Started: %d | Repairs Started: %d | Replies Sent: %d | Notices: %d",
            self.stats.rooms_assigned,
            self.stats.cleanings_started,
            self.stats.repairs_started,
            self.stats.messages_replied,
            self.stats.notices_received,
        )
        if self.stats.errors:
            logger.warning("Recorded errors (%d):", len(self.stats.errors))
            for err in self.stats.errors[-10:]:
                logger.warning("  - %s", err)
