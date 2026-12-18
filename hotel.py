"""Pure hotel domain logic: room suitability, comment parsing, message triage, and notice parsing."""

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from models import Booking, ROOM_SIZE_RANK, Room, VALID_TOPICS


def parse_hotel_minutes(time_str: Optional[str]) -> Optional[int]:
    """Convert a hotel time string (e.g. '08:45', '1:25pm', or ISO) into minutes since 00:00."""
    if not time_str:
        return None
    match = re.search(r"(\d{1,2}):(\d{2})\s*(am|pm)?", str(time_str), re.IGNORECASE)
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2))
    ampm = (match.group(3) or "").lower()
    if ampm == "pm" and hour < 12:
        hour += 12
    elif ampm == "am" and hour == 12:
        hour = 0
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return hour * 60 + minute
    return None


@dataclass
class RoomRequirements:
    """Structured room requirements derived from booking fields and guest comments."""

    min_rank: int
    require_floor_1: bool = False
    max_floor: Optional[int] = None
    preferred_floor: Optional[int] = None
    prefer_high_floor: bool = False
    prefer_quiet: bool = False
    avoid_floor_1: bool = False
    prefer_upgrade: bool = False
    preferred_room: Optional[int] = None
    notes: List[str] = field(default_factory=list)


def parse_booking_requirements(booking: Booking) -> RoomRequirements:
    """Inspect booking fields and comment text to determine room suitability rules."""
    base_rank = ROOM_SIZE_RANK.get(booking.room_type.lower(), 1)
    req = RoomRequirements(min_rank=base_rank)

    comment = (booking.comment or "").lower()

    # Step-free flag from booking
    if booking.step_free:
        req.require_floor_1 = True
        req.notes.append("booking.step_free=True")

    # Floor 1 / accessibility comments (English + multilingual)
    floor_1_phrases = (
        "step free",
        "step-free",
        "wheelchair",
        "no stairs",
        "cannot climb",
        "can't climb",
        "ground floor",
        "first floor",
        "1st floor",
        "floor 1",
        "mobility",
        "crutches",
        "bad knee",
        "bad knees",
        "elderly",
        "stroller",
        "planta baja",
        "sin escaleras",
        "silla de ruedas",
        "rez-de-chaussée",
        "rez de chaussee",
        "sans escalier",
        "fauteuil roulant",
        "erdgeschoss",
        "keine treppen",
        "rollstuhl",
        "piano terra",
    )
    if any(phrase in comment for phrase in floor_1_phrases):
        req.require_floor_1 = True
        req.notes.append("comment requests ground/step-free floor 1")

    # Maximum floor limits (e.g. scared of heights / nothing above 2nd floor)
    if not req.require_floor_1:
        if any(p in comment for p in ("nothing above the second", "nothing above 2", "nothing above floor 2", "not above floor 2", "not above the second", "below floor 3", "below 3rd floor", "max floor 2")):
            req.max_floor = 2
            req.notes.append("comment limits max floor to 2")
        elif any(p in comment for p in ("nothing above the third", "nothing above 3", "nothing above floor 3", "not above floor 3", "below floor 4", "max floor 3")):
            req.max_floor = 3
            req.notes.append("comment limits max floor to 3")
        elif any(p in comment for p in ("scared of heights", "afraid of heights", "fear of heights", "low floor", "lower floor")):
            req.max_floor = 2
            req.notes.append("heights/low-floor preference limits max floor to 2")

    # Specific floor requests (only if floor 1 is not strictly required)
    if not req.require_floor_1:
        if any(p in comment for p in ("floor 2", "2nd floor", "second floor")) and req.max_floor is None:
            req.preferred_floor = 2
        elif any(p in comment for p in ("floor 3", "3rd floor", "third floor")):
            req.preferred_floor = 3
        elif any(p in comment for p in ("floor 4", "4th floor", "fourth floor", "top floor")):
            req.preferred_floor = 4

        if any(p in comment for p in ("high floor", "higher floor", "upper floor", "top floor", "good view")):
            req.prefer_high_floor = True
            req.avoid_floor_1 = True

        if any(p in comment for p in ("not ground", "not on ground", "no ground floor", "away from street")):
            req.avoid_floor_1 = True

    # Quiet / noise preference
    if any(p in comment for p in ("quiet", "light sleeper", "peaceful", "baby sleeping", "away from noise")):
        req.prefer_quiet = True
        if not req.require_floor_1:
            req.avoid_floor_1 = True

    # Specific room mention (e.g. "room 304")
    room_match = re.search(r"\broom\s*(\d{3})\b", comment)
    if room_match:
        req.preferred_room = int(room_match.group(1))
        req.notes.append(f"comment mentions room {req.preferred_room}")

    # Room size / children / extra bed / extra guest requirements
    needs_bigger_explicit = any(
        p in comment
        for p in (
            "bigger bed",
            "larger bed",
            "bigger room",
            "larger room",
            "bigger than",
            "larger than",
            "need a bigger",
            "need bigger",
            "upgrade",
        )
    )
    extra_companion = any(
        p in comment
        for p in (
            "double",
            "two beds",
            "twin",
            "extra bed",
            "crib",
            "cot",
            "partner",
            "spouse",
            "couple",
            "wife",
            "husband",
            "sister",
            "brother",
            "friend",
            "colleague",
            "joining me",
            "coming with me",
            "2 guests",
            "two guests",
            "2 people",
            "two people",
            "two of us",
            "2 of us",
            "two adults",
            "2 adults",
            "for two",
            "for 2",
            "king bed",
            "queen bed",
        )
    )

    if booking.children >= 2 or any(
        p in comment for p in ("family room", "2 kids", "two kids", "3 guests", "4 guests", "three guests", "four guests", "three of us", "3 of us", "four of us", "4 of us", "3 people", "4 people")
    ):
        req.min_rank = max(req.min_rank, 3)
        req.notes.append("requires family-size room")
    elif req.min_rank == 1 and (booking.children >= 1 or extra_companion or needs_bigger_explicit):
        req.min_rank = max(req.min_rank, 2)
        req.notes.append("upgraded minimum to double due to children/companion/bigger-bed comment")
    elif req.min_rank == 2 and needs_bigger_explicit:
        req.min_rank = max(req.min_rank, 3)
        req.notes.append("upgraded minimum to family due to explicit bigger-room/bed request")
    elif req.min_rank == 2 and any(p in comment for p in ("extra bed", "crib", "cot", "spacious", "joining me")):
        req.prefer_upgrade = True
        req.notes.append("prefers upgrade to larger room")

    return req


def is_room_physically_ready(room: Room, reserved_rooms: Set[int]) -> bool:
    """Return True if a room is free, clean, no cleaner inside, and not broken/blocked."""
    if room.room in reserved_rooms:
        return False
    if room.occupied_by is not None:
        return False
    if not room.clean or room.cleaner_inside:
        return False
    if room.out_of_service or room.repair_needed or room.repair_in_progress:
        return False
    return True


def select_best_room(
    booking: Booking,
    rooms: Dict[int, Room],
    reserved_rooms: Set[int],
    allow_soft_fallback: bool = True,
) -> Optional[Room]:
    """Pick the best clean, free, suitable room for a booking.

    Hard rules (never violated):
    - Room must be free, clean, no cleaner inside, and operational.
    - Room size >= required minimum size (never smaller than booked).
    - If step_free or floor 1 is required, room MUST be on floor 1.
    """
    req = parse_booking_requirements(booking)

    candidates: List[Room] = []
    for room in rooms.values():
        if not is_room_physically_ready(room, reserved_rooms):
            continue
        if ROOM_SIZE_RANK.get(room.type, 0) < req.min_rank:
            continue
        if req.require_floor_1 and room.floor != 1:
            continue
        if req.max_floor is not None and room.floor > req.max_floor:
            continue
        candidates.append(room)

    if not candidates:
        return None

    # Apply soft floor constraint first if possible
    filtered = list(candidates)
    if req.avoid_floor_1:
        non_ground = [r for r in filtered if r.floor >= 2]
        if non_ground or not allow_soft_fallback:
            filtered = non_ground

    if req.preferred_floor is not None:
        exact_floor = [r for r in filtered if r.floor == req.preferred_floor]
        if exact_floor:
            filtered = exact_floor

    if not filtered:
        return None

    def score_room(r: Room) -> Tuple[int, int, int, int]:
        rank = ROOM_SIZE_RANK[r.type]
        # 1. Preferred specific room gets top priority
        specific_penalty = 0 if (req.preferred_room == r.room) else 1
        # 2. Match target size without wasting family rooms (unless upgrade preferred)
        target_rank = min(3, req.min_rank + 1) if req.prefer_upgrade else req.min_rank
        size_penalty = abs(rank - target_rank)
        if rank < req.min_rank:
            size_penalty += 100
        # 3. Preserve floor 1 for step-free guests, and floor 2 for max-floor=2 guests
        if not req.require_floor_1 and r.floor == 1:
            floor_tier_penalty = 2
        elif not req.require_floor_1 and req.max_floor is None and req.preferred_floor is None and r.floor == 2:
            floor_tier_penalty = 1
        else:
            floor_tier_penalty = 0
        # 4. High floor, quiet, or top-down default (keeps lower floors free for restricted guests)
        if req.prefer_high_floor:
            floor_order = -r.floor
        elif req.prefer_quiet:
            floor_order = -(r.floor * 10 + (r.room % 10))
        else:
            floor_order = -(r.floor * 10) + (r.room % 10)
        return (specific_penalty, size_penalty, floor_tier_penalty, floor_order)

    filtered.sort(key=score_room)
    return filtered[0]


def select_rooms_to_clean(
    rooms: Dict[int, Room],
    waiting_bookings: List[Booking],
    max_cleaners: int = 2,
) -> List[Room]:
    """Select dirty, unoccupied rooms to clean without exceeding max_cleaners."""
    active_cleaners = sum(
        1 for r in rooms.values() if r.cleaner_inside or r.cleaning_dispatched
    )
    available_slots = max(0, max_cleaners - active_cleaners)
    if available_slots == 0:
        return []

    dirty_rooms = [
        r
        for r in rooms.values()
        if not r.clean
        and not r.cleaner_inside
        and not r.cleaning_dispatched
        and r.occupied_by is None
    ]
    if not dirty_rooms:
        return []

    # Check what kinds of rooms waiting arriving guests urgently need
    need_floor_1 = any(parse_booking_requirements(b).require_floor_1 for b in waiting_bookings)
    needed_ranks = {parse_booking_requirements(b).min_rank for b in waiting_bookings}

    def clean_priority(r: Room) -> Tuple[int, int, int, int]:
        helps_waiting = 0
        if waiting_bookings:
            r_rank = ROOM_SIZE_RANK.get(r.type, 1)
            if any(r_rank >= nr for nr in needed_ranks) and (not need_floor_1 or r.floor == 1):
                helps_waiting = -1
        # Prioritize rooms that have been dirty longest (smallest dirty_since_min)
        dirty_time = r.dirty_since_min if r.dirty_since_min is not None else 0
        # Avoid wasting cleaner on out-of-service rooms unless nothing else needs cleaning
        oos_penalty = 1 if r.out_of_service else 0
        return (oos_penalty, helps_waiting, dirty_time, r.room)

    dirty_rooms.sort(key=clean_priority)
    return dirty_rooms[:available_slots]


@dataclass
class MessageAnalysis:
    """Result of classifying and generating a safe reply to a guest message."""

    topics: List[str]
    escalate: bool
    reply_text: str
    needs_repair: bool = False
    urgent_safety: bool = False
    severe_uninhabitable: bool = False
    mentioned_room: Optional[int] = None


def analyze_message(text: str, guest_room: Optional[int] = None) -> MessageAnalysis:
    """Classify a guest message into API topics, escalation flag, repair need, and reply."""
    lower = (text or "").lower()
    topics: List[str] = []

    room_match = re.search(r"\broom\s*(\d{3})\b", lower)
    mentioned_room = int(room_match.group(1)) if room_match else guest_room

    # 1. Safety (could someone get hurt?)
    safety_keywords = (
        "hurt",
        "injury",
        "injured",
        "unsafe",
        "danger",
        "dangerous",
        "spark",
        "sparks",
        "smoke",
        "fire",
        "burning",
        "gas",
        "carbon monoxide",
        "shock",
        "exposed wire",
        "live wire",
        "broken glass",
        "shattered",
        "blood",
        "slip",
        "slippery",
        "fell",
        "fall",
        "lock doesn't work",
        "lock is broken",
        "door won't lock",
        "can't lock",
        "cannot lock",
        "intruder",
        "medical",
        "ambulance",
        "allergic",
        "mold",
        "flooding",
        "collapse",
        "peligro",
        "fuego",
        "humo",
        "chispas",
        "herido",
        "sangre",
        "no cierra",
        "incendie",
        "fumée",
        "étincelles",
        "blessé",
        "feuer",
        "rauch",
        "gefährlich",
        "pericolo",
    )
    urgent_safety = any(k in lower for k in safety_keywords)
    if urgent_safety:
        topics.append("safety")

    # 2. Refund / money back (NEVER promise a refund!)
    refund_keywords = (
        "refund",
        "money back",
        "reimburse",
        "reimbursement",
        "compensation",
        "compensate",
        "discount",
        "partial refund",
        "full refund",
        "chargeback",
        "credit back",
        "waive",
        "reembolso",
        "devolver el dinero",
        "remboursement",
        "rückerstattung",
        "geld zurück",
        "rimborso",
    )
    wants_refund = any(k in lower for k in refund_keywords)
    if wants_refund:
        topics.append("refund")

    # 3. Room problem / broken items
    problem_keywords = (
        "broken",
        "not working",
        "doesn't work",
        "does not work",
        "won't work",
        "stopped working",
        "leak",
        "leaking",
        "drip",
        "dripping",
        "flood",
        "clogged",
        "blocked",
        "no hot water",
        "cold water",
        "no water",
        "air conditioning",
        "aircon",
        "a/c",
        "ac",
        "heater",
        "heating",
        "thermostat",
        "toilet",
        "shower",
        "bathroom",
        "not what we paid for",
        "sink",
        "tap",
        "faucet",
        "lamp",
        "light",
        "bulb",
        "outlet",
        "socket",
        "power",
        "electricity",
        "tv",
        "television",
        "wifi",
        "wi-fi",
        "internet",
        "window",
        "door",
        "lock",
        "bed",
        "mattress",
        "dirty",
        "stain",
        "smell",
        "odor",
        "odour",
        "bug",
        "cockroach",
        "ants",
        "towel",
        "repair",
        "fix",
        "maintenance",
        # Multilingual (ES / FR / DE / IT)
        "ducha",
        "no funciona",
        "poca agua",
        "sin agua",
        "agua caliente",
        "roto",
        "rota",
        "arreglar",
        "arreglarla",
        "reparar",
        "grifo",
        "calefacción",
        "calefaccion",
        "aire acondicionado",
        "baño",
        "enchufe",
        "cerradura",
        "gotea",
        "fuga",
        "douche",
        "ne fonctionne pas",
        "cassé",
        "réparer",
        "dusche",
        "funktioniert nicht",
        "kaputt",
        "reparieren",
        "doccia",
        "non funziona",
        "rotto",
    )
    # Strip "next door" so neighbour noise never falsely triggers broken "door"
    room_check_text = re.sub(r"\bnext\s+door\b", "", lower)

    def matches_any(text_to_search: str, terms: Tuple[str, ...]) -> bool:
        for term in terms:
            if " " in term or "-" in term or "/" in term or ":" in term or "?" in term:
                if term in text_to_search:
                    return True
            else:
                if re.search(r"\b" + re.escape(term) + r"\b", text_to_search):
                    return True
        return False

    has_room_problem = matches_any(room_check_text, problem_keywords)
    if has_room_problem:
        topics.append("room_problem")

    # Determine whether a physical repair technician is needed (vs just housekeeping/question)
    repair_keywords = (
        "broken",
        "not working",
        "doesn't work",
        "does not work",
        "won't work",
        "stopped working",
        "leak",
        "leaking",
        "clogged",
        "blocked",
        "no hot water",
        "no water",
        "air conditioning",
        "aircon",
        "a/c",
        "ac",
        "heater",
        "heating",
        "toilet",
        "shower",
        "sink",
        "tap",
        "faucet",
        "light",
        "bulb",
        "outlet",
        "socket",
        "power",
        "spark",
        "tv",
        "window",
        "door",
        "lock",
        "repair",
        "fix",
        "maintenance",
        "exposed wire",
        "broken glass",
        # Multilingual repair phrases
        "no funciona",
        "poca agua",
        "roto",
        "rota",
        "arreglar",
        "arreglarla",
        "reparar",
        "gotea",
        "fuga",
        "ne fonctionne pas",
        "cassé",
        "réparer",
        "funktioniert nicht",
        "kaputt",
        "reparieren",
        "non funziona",
        "rotto",
    )
    needs_repair = matches_any(room_check_text, repair_keywords)

    severe_keywords = (
        "flood",
        "no water",
        "no electricity",
        "power out",
        "spark",
        "smoke",
        "gas",
        "door won't lock",
        "can't lock",
        "cannot lock",
        "lock is broken",
        "broken glass",
        "exposed wire",
    )
    severe_uninhabitable = any(k in room_check_text for k in severe_keywords)

    # 4. Noise
    noise_keywords = (
        "noise",
        "noisy",
        "loud",
        "party",
        "barking",
        "music",
        "shouting",
        "construction",
        "bang",
        "ruido",
        "ruidoso",
        "gritando",
        "bruit",
        "bruyant",
        "lärm",
        "laut",
        "rumore",
    )
    if matches_any(lower, noise_keywords):
        topics.append("noise")

    # 5. Late arrival
    late_keywords = (
        "late arrival",
        "arrive late",
        "arriving late",
        "delayed",
        "flight delay",
        "running late",
        "after 20:",
        "after 21:",
        "late check-in",
        "late checkin",
        "stuck in traffic",
        "arriving after",
        "arrive after",
        "late tonight",
        "llegar tarde",
        "llegamos tarde",
        "retraso",
        "retrasado",
        "arriver tard",
        "en retard",
        "spät ankommen",
        "verspätung",
        "ritardo",
    )
    if any(k in lower for k in late_keywords):
        topics.append("late_arrival")

    # 6. Early check-in
    early_keywords = (
        "early check-in",
        "early checkin",
        "early arrival",
        "arrive early",
        "arriving early",
        "before check-in",
        "before checkin",
        "check in early",
        "check-in early",
        "hours before",
        "drop bags",
        "leave luggage",
        "entrar antes",
        "antes del check-in",
        "llegar temprano",
        "arriver tôt",
        "früher einchecken",
    )
    if any(k in lower for k in early_keywords):
        topics.append("early_checkin")

    # 7. Lost property
    lost_keywords = (
        "lost",
        "left behind",
        "forgot",
        "missing",
        "charger",
        "passport",
        "wallet",
        "keys",
        "jacket",
        "bag",
        "found",
        "perdido",
        "olvidado",
        "perdu",
        "oublié",
        "verloren",
        "vergessen",
    )
    if any(k in lower for k in lost_keywords) and not ("lost power" in lower or "lost water" in lower):
        topics.append("lost_property")

    # 8. Question (fallback or explicit question)
    question_keywords = (
        "?",
        "what time",
        "when is",
        "where is",
        "how do",
        "do you have",
        "is there",
        "could you tell",
        "can i",
        "wifi password",
        "breakfast",
        "parking",
        "checkout",
    )
    if any(k in lower for k in question_keywords) or not topics:
        topics.append("question")

    # Keep only documented topics in valid order without duplicates
    ordered_topics = [t for t in VALID_TOPICS if t in topics]

    # Escalate ONLY when guest wants money back or someone could get hurt
    escalate = urgent_safety or wants_refund

    # Compose clear, polite reply (NEVER promise a refund!)
    reply_parts: List[str] = []
    if urgent_safety:
        reply_parts.append(
            "Thank you for alerting us right away. Your safety is our top priority—"
            "we have escalated this urgently to our duty manager and team to assist immediately."
        )
    if wants_refund:
        reply_parts.append(
            "I have forwarded your refund request to our hotel manager for review, as only a manager "
            "can approve refunds or billing adjustments, and they will follow up with you directly."
        )
    if needs_repair:
        reply_parts.append(
            "We have scheduled our maintenance technician to inspect and repair the issue as soon as possible."
        )
    elif "room_problem" in ordered_topics and not urgent_safety:
        reply_parts.append(
            "We apologize for the inconvenience with your room and our team is addressing this promptly."
        )
    if "noise" in ordered_topics:
        reply_parts.append(
            "We are sorry about the noise disturbance and our staff will look into quieting the area right away."
        )
    if "late_arrival" in ordered_topics:
        reply_parts.append(
            "Thank you for letting us know about your late arrival. We have noted it on your booking."
        )
    if "early_checkin" in ordered_topics:
        reply_parts.append(
            "We have noted your early check-in request and will get a suitable clean room ready as soon as possible."
        )
    if "lost_property" in ordered_topics:
        reply_parts.append(
            "Our front desk and housekeeping team are checking our lost-and-found records and will update you shortly."
        )
    if not reply_parts:
        reply_parts.append(
            "Thank you for reaching out to our front desk. We have received your message and our team is happy to assist you."
        )

    return MessageAnalysis(
        topics=ordered_topics,
        escalate=escalate,
        reply_text=" ".join(reply_parts),
        needs_repair=needs_repair,
        urgent_safety=urgent_safety,
        severe_uninhabitable=severe_uninhabitable,
        mentioned_room=mentioned_room,
    )


@dataclass
class NoticePlan:
    """Actionable interpretation of a plain-English management notice."""

    closed_rooms: Set[int] = field(default_factory=set)
    closed_floors: Set[int] = field(default_factory=set)
    rooms_to_clean: Set[int] = field(default_factory=set)
    rooms_to_repair: Set[int] = field(default_factory=set)
    move_guests_out: bool = False
    deadline_str: Optional[str] = None
    closed_until_min: Optional[int] = None
    notes: List[str] = field(default_factory=list)


def analyze_notice(text: str) -> NoticePlan:
    """Extract common room/floor closures, repairs, or evacuation instructions from a notice."""
    lower = (text or "").lower()
    plan = NoticePlan()

    deadline_match = re.search(r"\b(?:by|before|until|at)\s+(\d{1,2}:\d{2})\b", lower)
    if deadline_match:
        plan.deadline_str = deadline_match.group(1)

    # Detect temporary window such as "at 17:04 and stay that way for one hour" or "until 18:00"
    until_match = re.search(r"\buntil\s+(\d{1,2}:\d{2}(?:\s*(?:am|pm))?)\b", lower)
    if until_match:
        plan.closed_until_min = parse_hotel_minutes(until_match.group(1))
    else:
        at_match = re.search(r"\b(?:at|from)\s+(\d{1,2}:\d{2}(?:\s*(?:am|pm))?)\b", lower)
        dur_match = re.search(r"\bfor\s+(one|two|three|1|2|3|30|45|60|90)\s+(hour|hours|minute|minutes|min)\b", lower)
        if at_match and dur_match:
            start_min = parse_hotel_minutes(at_match.group(1))
            num_word = dur_match.group(1)
            word_to_num = {"one": 1, "two": 2, "three": 3}
            qty = word_to_num.get(num_word) or int(num_word)
            unit = dur_match.group(2)
            dur_mins = qty * 60 if unit.startswith("hour") else qty
            if start_min is not None:
                plan.closed_until_min = start_min + dur_mins

    # Detect explicit room numbers mentioned (101-405)
    mentioned_rooms = {
        int(m) for m in re.findall(r"\b([1-4]0[1-5])\b", lower)
    }

    # Detect explicit floors mentioned
    floor_patterns = {
        1: ("floor 1", "1st floor", "first floor"),
        2: ("floor 2", "2nd floor", "second floor"),
        3: ("floor 3", "3rd floor", "third floor"),
        4: ("floor 4", "4th floor", "fourth floor"),
    }
    mentioned_floors: Set[int] = set()
    for fl, phrases in floor_patterns.items():
        if any(p in lower for p in phrases):
            mentioned_floors.add(fl)

    evacuate_phrases = (
        "move",
        "evacuate",
        "relocate",
        "out of service",
        "out-of-service",
        "closed",
        "shutoff",
        "shut off",
        "shut down",
        "outage",
        "no water",
        "no power",
        "leak",
        "unusable",
        "clear",
        "empty",
        "vacate",
    )
    is_closure = any(p in lower for p in evacuate_phrases)
    is_repair = any(p in lower for p in ("repair", "fix", "broken", "leak", "maintenance", "plumber", "electric"))
    is_clean = any(p in lower for p in ("clean", "inspection", "sanitize", "housekeeping"))

    if is_closure:
        plan.move_guests_out = True
        plan.closed_rooms.update(mentioned_rooms)
        plan.closed_floors.update(mentioned_floors)
        if mentioned_rooms:
            plan.notes.append(f"Close/evacuate rooms {sorted(mentioned_rooms)}")
        if mentioned_floors:
            plan.notes.append(f"Close/evacuate floors {sorted(mentioned_floors)}")

    if is_repair and mentioned_rooms:
        plan.rooms_to_repair.update(mentioned_rooms)
        plan.notes.append(f"Repair rooms {sorted(mentioned_rooms)}")

    if is_clean and mentioned_rooms and not is_repair:
        plan.rooms_to_clean.update(mentioned_rooms)
        plan.notes.append(f"Clean rooms {sorted(mentioned_rooms)}")

    return plan
