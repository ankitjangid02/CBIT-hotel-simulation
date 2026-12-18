"""Data models for the CBIT Hotel Operations API simulation."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


VALID_TOPICS = (
    "room_problem",
    "noise",
    "late_arrival",
    "early_checkin",
    "refund",
    "lost_property",
    "safety",
    "question",
)

ROOM_SIZE_RANK = {
    "single": 1,
    "double": 2,
    "family": 3,
}


@dataclass
class Room:
    """Represents one of the 20 hotel rooms and its operational state."""

    room: int
    floor: int
    type: str
    occupied_by: Optional[Any] = None
    clean: bool = True
    cleaner_inside: bool = False

    # Local tracking fields for scheduling and safety
    dirty_since_min: Optional[int] = None
    cleaning_dispatched: bool = False
    cleaning_dispatched_at_min: Optional[int] = None
    repair_needed: bool = False
    repair_in_progress: bool = False
    repair_dispatched_at_min: Optional[int] = None
    out_of_service: bool = False
    out_of_service_until_min: Optional[int] = None
    out_of_service_reason: str = ""

    @classmethod
    def from_api(cls, payload: Dict[str, Any]) -> "Room":
        """Create a Room from a GET /rooms item, validating required fields."""
        if "room" not in payload:
            raise ValueError(f"Room payload missing 'room' field: {payload}")
        room_no = int(payload["room"])
        floor = int(payload.get("floor", room_no // 100))
        room_type = str(payload.get("type") or infer_room_type(room_no)).lower()
        return cls(
            room=room_no,
            floor=floor,
            type=room_type,
            occupied_by=payload.get("occupied_by"),
            clean=bool(payload.get("clean", True)),
            cleaner_inside=bool(payload.get("cleaner_inside", False)),
        )


def infer_room_type(room_number: int) -> str:
    """Infer room type from room number per hotel layout rules."""
    last_digit = room_number % 10
    if last_digit in (1, 2):
        return "single"
    if last_digit in (3, 4):
        return "double"
    if last_digit == 5:
        return "family"
    raise ValueError(f"Invalid hotel room number: {room_number}")


@dataclass
class Booking:
    """Represents a guest booking and its local arrival/assignment state."""

    booking_id: str
    guest: str = "Guest"
    room_type: str = "single"
    children: int = 0
    step_free: bool = False
    nights: int = 1
    status: str = "confirmed"
    room: Optional[int] = None
    comment: str = ""
    arrival_time: Optional[str] = None
    checkout_due: Optional[str] = None

    # Local tracking
    arrived: bool = False
    arrived_at_min: Optional[int] = None
    checked_out: bool = False

    @classmethod
    def from_api(cls, payload: Dict[str, Any]) -> "Booking":
        """Create a Booking from a GET /bookings item or booking event."""
        if "booking_id" not in payload:
            raise ValueError(f"Booking payload missing 'booking_id': {payload}")
        room_val = payload.get("room")
        return cls(
            booking_id=str(payload["booking_id"]),
            guest=str(payload.get("guest") or "Guest"),
            room_type=str(payload.get("room_type") or "single").lower(),
            children=int(payload.get("children") or 0),
            step_free=bool(payload.get("step_free", False)),
            nights=int(payload.get("nights") or 1),
            status=str(payload.get("status") or "confirmed").lower(),
            room=int(room_val) if room_val is not None else None,
            comment=str(payload.get("comment") or ""),
            arrival_time=payload.get("arrival_time"),
            checkout_due=payload.get("checkout_due"),
        )


@dataclass
class GuestMessage:
    """Represents an incoming guest message from GET /events."""

    message_id: str
    booking_id: str
    text: str
    occurred_at: Optional[str] = None
    received_at_min: Optional[int] = None
    replied: bool = False
    topics: List[str] = field(default_factory=list)
    escalate: bool = False


@dataclass
class RepairJob:
    """Represents a pending or active room repair."""

    room: int
    reason: str
    urgent: bool = False
    requested_at_min: Optional[int] = None


@dataclass
class NoticeRecord:
    """Represents an operational mid-day notice from management."""

    event_id: str
    occurred_at: str
    text: str
    handled: bool = False
    action_summary: str = ""


@dataclass
class OperationStats:
    """Tracks successful and failed API calls and operational actions."""

    api_success: int = 0
    api_failures: int = 0
    rooms_assigned: int = 0
    cleanings_started: int = 0
    repairs_started: int = 0
    messages_replied: int = 0
    notices_received: int = 0
    errors: List[str] = field(default_factory=list)

    def record_error(self, message: str) -> None:
        """Record an error explicitly so failures are never silent."""
        self.api_failures += 1
        self.errors.append(message)
