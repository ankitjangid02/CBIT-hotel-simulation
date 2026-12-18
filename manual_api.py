"""Small CLI helper to inspect state or call CBIT Hotel API endpoints by hand."""

import argparse
import json
import sys

from api_client import ApiError, HotelApiClient


def main() -> int:
    parser = argparse.ArgumentParser(description="Manual CBIT Hotel API CLI helper")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="GET /status")
    sub.add_parser("rooms", help="GET /rooms")
    sub.add_parser("bookings", help="GET /bookings")

    ev_p = sub.add_parser("events", help="GET /events?after=...")
    ev_p.add_argument("--after", type=int, default=0)

    assign_p = sub.add_parser("assign", help="POST /assign")
    assign_p.add_argument("booking_id")
    assign_p.add_argument("room", type=int)

    clean_p = sub.add_parser("clean", help="POST /clean")
    clean_p.add_argument("room", type=int)

    repair_p = sub.add_parser("repair", help="POST /repair")
    repair_p.add_argument("room", type=int)

    reply_p = sub.add_parser("reply", help="POST /reply")
    reply_p.add_argument("message_id")
    reply_p.add_argument("text")
    reply_p.add_argument("--topics", nargs="+", required=True)
    reply_p.add_argument("--escalate", action="store_true")

    args = parser.parse_args()
    client = HotelApiClient()

    try:
        if args.command == "status":
            res = client.get_status()
        elif args.command == "rooms":
            res = client.get_rooms()
        elif args.command == "bookings":
            res = client.get_bookings()
        elif args.command == "events":
            res = client.get_events(after=args.after)
        elif args.command == "assign":
            res = client.assign_room(args.booking_id, args.room)
        elif args.command == "clean":
            res = client.clean_room(args.room)
        elif args.command == "repair":
            res = client.repair_room(args.room)
        elif args.command == "reply":
            res = client.reply_message(args.message_id, args.text, args.topics, args.escalate)
        else:
            return 1
        print(json.dumps(res, indent=2))
        return 0
    except ApiError as exc:
        print(f"API Error (HTTP {exc.status_code}): {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
