"""Comprehensive test suite for API client, hotel rules, error handling, and full simulation."""

import json
import logging
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Dict, List

from api_client import ApiError, HotelApiClient, NoDayRunningError
from hotel import (
    analyze_message,
    analyze_notice,
    parse_booking_requirements,
    select_best_room,
    select_rooms_to_clean,
)
from models import Booking, Room
from simulation import HotelOperationsEngine


def make_20_rooms() -> List[Dict[str, Any]]:
    rooms = []
    for floor in range(1, 5):
        for unit in range(1, 6):
            r_no = floor * 100 + unit
            r_type = "single" if unit in (1, 2) else ("double" if unit in (3, 4) else "family")
            rooms.append(
                {
                    "room": r_no,
                    "floor": floor,
                    "type": r_type,
                    "occupied_by": None,
                    "clean": True,
                    "cleaner_inside": False,
                }
            )
    return rooms


class MockHotelServerState:
    """In-memory mock of the CBIT Hotel API for end-to-end HTTP testing."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.hotel_time = "06:00"
        self.day_running = True
        self.finished = False
        self.rooms = {r["room"]: r for r in make_20_rooms()}
        self.bookings: Dict[str, Dict[str, Any]] = {}
        self.events: List[Dict[str, Any]] = []
        self.requests_log: List[Dict[str, Any]] = []
        self.replies: Dict[str, Dict[str, Any]] = {}
        self.status_calls = 0
        self.force_429_once = False
        self.force_bad_json_once = False
        self.force_assign_error_once = False


def create_mock_server(state: MockHotelServerState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send_json(self, code: int, payload: Any) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            with state.lock:
                if self.headers.get("Authorization") != "Bearer test_secret_key":
                    self._send_json(401, {"error": "Unauthorized"})
                    return

                if state.force_429_once:
                    state.force_429_once = False
                    self._send_json(429, {"error": "Too many requests"})
                    return

                if state.force_bad_json_once:
                    state.force_bad_json_once = False
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b"{not-valid-json")
                    return

                if not state.day_running:
                    self._send_json(409, {"error": "No hotel day is running. Start one on your interview page."})
                    return

                path = self.path.split("?")[0]
                if path == "/status":
                    state.status_calls += 1
                    if state.status_calls >= 5:
                        state.finished = True
                    self._send_json(200, {"finished": state.finished, "hotel_time": state.hotel_time})
                elif path == "/rooms":
                    self._send_json(200, {"rooms": list(state.rooms.values()), "hotel_time": state.hotel_time})
                elif path == "/bookings":
                    self._send_json(200, {"bookings": list(state.bookings.values()), "hotel_time": state.hotel_time})
                elif path == "/events":
                    after = 0
                    if "after=" in self.path:
                        after = int(self.path.split("after=")[1].split("&")[0])
                    batch = [e for e in state.events if int(e["event_id"]) > after][:50]
                    next_id = int(batch[-1]["event_id"]) if batch else after
                    self._send_json(200, {"events": batch, "next": next_id, "hotel_time": state.hotel_time})
                else:
                    self._send_json(404, {"error": "Not found"})

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8") if length else "{}"
            body = json.loads(raw)

            with state.lock:
                if self.headers.get("Authorization") != "Bearer test_secret_key":
                    self._send_json(401, {"error": "Unauthorized"})
                    return

                path = self.path.split("?")[0]
                state.requests_log.append({"path": path, "body": body})

                if path == "/assign":
                    if state.force_assign_error_once:
                        state.force_assign_error_once = False
                        self._send_json(400, {"error": "Simulated assign failure"})
                        return
                    bid = str(body["booking_id"])
                    rn = int(body["room"])
                    # Clear previous room if moving
                    for r in state.rooms.values():
                        if r["occupied_by"] == bid:
                            r["occupied_by"] = None
                            r["clean"] = False
                    state.rooms[rn]["occupied_by"] = bid
                    if bid in state.bookings:
                        state.bookings[bid]["room"] = rn
                    self._send_json(200, {"ok": True, "hotel_time": state.hotel_time})

                elif path == "/clean":
                    rn = int(body["room"])
                    state.rooms[rn]["cleaner_inside"] = True
                    self._send_json(200, {"ok": True, "hotel_time": state.hotel_time})

                elif path == "/repair":
                    rn = int(body["room"])
                    self._send_json(200, {"ok": True, "hotel_time": state.hotel_time})

                elif path == "/reply":
                    mid = str(body["message_id"])
                    if mid in state.replies:
                        self._send_json(409, {"error": "Already replied"})
                        return
                    state.replies[mid] = body
                    self._send_json(200, {"ok": True, "hotel_time": state.hotel_time})

                else:
                    self._send_json(404, {"error": "Not found"})

    server = HTTPServer(("127.0.0.1", 0), Handler)
    return server


class HotelDomainTests(unittest.TestCase):
    def test_step_free_and_comments_and_upgrades(self):
        rooms = {r["room"]: Room.from_api(r) for r in make_20_rooms()}

        # Step-free guest must get floor 1 even if higher floors exist
        b_step = Booking(booking_id="B1", room_type="single", step_free=True)
        chosen = select_best_room(b_step, rooms, reserved_rooms=set())
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen.floor, 1)
        self.assertEqual(chosen.type, "single")

        # Non-step-free unrestricted guest prefers top floor to preserve floors 1 and 2
        b_norm = Booking(booking_id="B2", room_type="single", step_free=False)
        chosen2 = select_best_room(b_norm, rooms, reserved_rooms=set())
        self.assertIsNotNone(chosen2)
        self.assertEqual(chosen2.floor, 4)

        # Comment requesting quiet high floor
        b_quiet = Booking(booking_id="B3", room_type="double", comment="Light sleeper, quiet high floor please")
        chosen3 = select_best_room(b_quiet, rooms, reserved_rooms=set())
        self.assertIsNotNone(chosen3)
        self.assertEqual(chosen3.floor, 4)
        self.assertEqual(chosen3.type, "double")

        # Single booking with child upgrades to double/family
        b_child = Booking(booking_id="B4", room_type="single", children=1, comment="Need a crib for baby")
        req = parse_booking_requirements(b_child)
        self.assertGreaterEqual(req.min_rank, 2)
        chosen4 = select_best_room(b_child, rooms, reserved_rooms=set())
        self.assertIsNotNone(chosen4)
        self.assertIn(chosen4.type, ("double", "family"))

        # Heights fear / nothing above 2nd floor
        b_heights = Booking(
            booking_id="B5",
            room_type="double",
            comment="I am scared of heights, nothing above the second floor please.",
        )
        chosen5 = select_best_room(b_heights, rooms, reserved_rooms=set())
        self.assertIsNotNone(chosen5)
        self.assertLessEqual(chosen5.floor, 2)

        # Companion joining / bigger bed than booked
        b_sister = Booking(
            booking_id="B6",
            room_type="single",
            comment="My sister is joining me now, so we need a bigger bed than I booked.",
        )
        chosen6 = select_best_room(b_sister, rooms, reserved_rooms=set())
        self.assertIsNotNone(chosen6)
        self.assertIn(chosen6.type, ("double", "family"))

    def test_cleaner_concurrency_and_never_clean_occupied(self):
        rooms = {r["room"]: Room.from_api(r) for r in make_20_rooms()}
        rooms[101].clean = False
        rooms[101].dirty_since_min = 400
        rooms[102].clean = False
        rooms[102].dirty_since_min = 410
        rooms[103].clean = False
        rooms[103].occupied_by = "B99"  # occupied -> must NOT clean!
        rooms[201].clean = False
        rooms[201].dirty_since_min = 420

        selected = select_rooms_to_clean(rooms, waiting_bookings=[], max_cleaners=2)
        self.assertEqual([r.room for r in selected], [101, 102])
        self.assertNotIn(103, [r.room for r in selected])

    def test_message_triage_and_no_refund_promise(self):
        # Refund request -> escalate=True, refund topic, never promise money back
        m_refund = analyze_message("The sink leaked and I want a full refund right now!", guest_room=203)
        self.assertTrue(m_refund.escalate)
        self.assertIn("refund", m_refund.topics)
        self.assertIn("room_problem", m_refund.topics)
        self.assertTrue(m_refund.needs_repair)
        self.assertNotIn("will refund", m_refund.reply_text.lower())
        self.assertNotIn("promise", m_refund.reply_text.lower())
        self.assertIn("manager", m_refund.reply_text.lower())

        # Safety hazard -> escalate=True, safety topic
        m_safety = analyze_message("There are sparks coming from the outlet and it might hurt someone!", guest_room=304)
        self.assertTrue(m_safety.escalate)
        self.assertIn("safety", m_safety.topics)
        self.assertTrue(m_safety.urgent_safety)
        self.assertTrue(m_safety.needs_repair)

        # Normal late arrival + question -> escalate=False
        m_late = analyze_message("My flight is delayed so I will arrive late. What time is breakfast?")
        self.assertFalse(m_late.escalate)
        self.assertIn("late_arrival", m_late.topics)
        self.assertIn("question", m_late.topics)

        # Next door shouting should NOT trigger broken "door" / room_problem
        m_next = analyze_message("The people next door have been shouting for an hour. Can someone please talk to them?")
        self.assertEqual(m_next.topics, ["noise", "question"])
        self.assertFalse(m_next.needs_repair)
        self.assertFalse(m_next.escalate)

        # Early check-in phrasing
        m_early = analyze_message("Any chance we can get into the room a couple of hours before check-in?")
        self.assertEqual(m_early.topics, ["early_checkin", "question"])

        # Spanish shower repair message
        m_es = analyze_message("La ducha no funciona, sale muy poca agua. ¿Pueden venir a arreglarla?", guest_room=401)
        self.assertIn("room_problem", m_es.topics)
        self.assertTrue(m_es.needs_repair)
        self.assertFalse(m_es.escalate)

        # Refund + bathroom dissatisfaction
        m_bath = analyze_message("I want my money back for last night. The bathroom was not what we paid for.")
        self.assertTrue(m_bath.escalate)
        self.assertIn("refund", m_bath.topics)
        self.assertIn("room_problem", m_bath.topics)

    def test_notice_parser(self):
        plan = analyze_notice("Floor 2 has a plumbing leak. Move all guests off floor 2 by 15:00.")
        self.assertEqual(plan.closed_floors, {2})
        self.assertTrue(plan.move_guests_out)
        self.assertEqual(plan.deadline_str, "15:00")

        plan_temp = analyze_notice(
            "A safety inspector is coming. Rooms 101 and 304 must be empty and clean at 17:04 "
            "and stay that way for one hour. Guests in those rooms need to be moved."
        )
        self.assertEqual(plan_temp.closed_rooms, {101, 304})
        self.assertEqual(plan_temp.closed_until_min, 18 * 60 + 4)


class ApiAndSimulationIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.state = MockHotelServerState()
        self.server = create_mock_server(self.state)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.server.server_address
        self.base_url = f"http://{host}:{port}"
        self.client = HotelApiClient(
            api_key="test_secret_key",
            base_url=self.base_url,
            min_request_interval=0.01,
            max_retries=2,
        )
        # Override client floor for fast test execution
        self.client.min_request_interval = 0.01

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_409_no_day_running_and_429_retry_and_bad_json(self):
        self.state.day_running = False
        with self.assertRaises(NoDayRunningError):
            self.client.get_status()

        self.state.day_running = True
        self.state.force_429_once = True
        res = self.client.get_status()
        self.assertIn("finished", res)

        self.state.force_bad_json_once = True
        with self.assertRaises(ApiError):
            self.client.get_rooms()

    def test_token_never_logged(self):
        with self.assertLogs("hotel.api", level=logging.DEBUG) as cm:
            self.client.get_status()
        joined = "\n".join(cm.output)
        self.assertNotIn("test_secret_key", joined)
        self.assertIn("Bearer ***", joined)

    def test_full_day_simulation_over_http(self):
        # Pre-seed initial dirty room and hourly bookings
        self.state.rooms[104]["clean"] = False
        self.state.bookings["B1"] = {
            "booking_id": "B1",
            "guest": "Alice",
            "room_type": "single",
            "children": 0,
            "step_free": False,
            "nights": 1,
            "status": "confirmed",
            "room": None,
            "comment": "Need ground floor please",
            "arrival_time": "08:00",
        }
        self.state.events = [
            {
                "event_id": 1,
                "type": "booking.created",
                "occurred_at": "07:00",
                "data": {
                    "booking_id": "B2",
                    "guest": "Bob",
                    "room_type": "double",
                    "children": 0,
                    "step_free": False,
                    "nights": 2,
                    "comment": "2nd floor preferred",
                },
            },
            {"event_id": 2, "type": "guest.arrived", "occurred_at": "08:05", "data": {"booking_id": "B1"}},
            {"event_id": 3, "type": "guest.arrived", "occurred_at": "09:00", "data": {"booking_id": "B2"}},
            {
                "event_id": 4,
                "type": "message.received",
                "occurred_at": "09:15",
                "data": {
                    "message_id": "M1",
                    "booking_id": "B2",
                    "text": "The shower tap is broken and I want a refund!",
                },
            },
            {"event_id": 5, "type": "cleaning.finished", "occurred_at": "09:30", "data": {"room": 104}},
            {"event_id": 6, "type": "repair.finished", "occurred_at": "10:00", "data": {"room": 203}},
            {
                "event_id": 7,
                "type": "notice",
                "occurred_at": "12:00",
                "data": {"text": "Floor 2 water leak! Move all guests off floor 2 by 14:00."},
            },
        ]

        # Force one assign failure first to verify error tracking + recovery on next cycle
        self.state.force_assign_error_once = True

        tmp_notice_log = Path("logs/test_notices.log")
        if tmp_notice_log.exists():
            tmp_notice_log.unlink()

        engine = HotelOperationsEngine(
            api_client=self.client,
            poll_interval=0.5,
            notices_log_path=tmp_notice_log,
        )
        stats = engine.run(max_cycles=6)

        # Verify failed API call was recorded (not silently ignored) and recovered
        self.assertGreaterEqual(stats.api_failures, 1)
        self.assertGreaterEqual(stats.rooms_assigned, 2)

        # Alice requested ground floor -> assigned floor 1
        alice_room = engine.bookings["B1"].room
        self.assertIsNotNone(alice_room)
        self.assertEqual(alice_room // 100, 1)

        # Bob was initially on floor 2 (203/204), then notice closed floor 2 -> relocated off floor 2!
        bob_room = engine.bookings["B2"].room
        self.assertIsNotNone(bob_room)
        self.assertNotEqual(bob_room // 100, 2)

        # Dirty room 104 got cleaned
        self.assertGreaterEqual(stats.cleanings_started, 1)
        # Broken tap triggered repair
        self.assertGreaterEqual(stats.repairs_started, 1)
        # Message M1 got replied once with escalate=True and refund + room_problem
        self.assertIn("M1", self.state.replies)
        reply = self.state.replies["M1"]
        self.assertTrue(reply["escalate"])
        self.assertIn("refund", reply["topics"])
        self.assertIn("room_problem", reply["topics"])

        if tmp_notice_log.exists():
            tmp_notice_log.unlink()


if __name__ == "__main__":
    unittest.main()
