# CBIT Hotel Operations API Simulation Runner

Automated Python 3 hotel operations backend built for the **CBIT PTE LTD — Full-Stack Developer (AI Automation & Business Operations)** technical assessment.

It connects directly to the CBIT / Azzurro Hotel v1 REST API, polls real-time hotel events (`06:00`–`22:00`), assigns suitable rooms to arriving guests, follows booking comments, schedules cleaning and repairs within worker limits, replies to and escalates guest messages safely, and responds to mid-day operational notices.

---

## Project Structure

```text
CBIT-2/
├── main.py                           # CLI entry point, logging setup, --status-check & runner start
├── api_client.py                     # Rate-limited HTTP client with Bearer auth, retries & safe logging
├── models.py                         # Dataclasses for Room, Booking, GuestMessage, RepairJob, Notice, Stats
├── hotel.py                          # Pure hotel rules: room scoring, comment/message/notice parsers
├── simulation.py                     # HotelOperationsEngine polling events and dispatching API actions
├── manual_api.py                     # Helper CLI for calling individual endpoints by hand during a run
├── test_hotel_system.py              # Unit tests + local mock HTTP server integration tests
├── requirements.txt                  # Python dependencies (requests, python-dotenv)
├── .env.example                      # Environment variable template (no secrets committed)
├── .gitignore                        # Ignores .env, logs/, __pycache__/
├── project_explanation_script.txt    # Spoken video/interview explanation script & Q&A
└── README.md                         # Project documentation and workflow
```

---

## Architecture & Execution Workflow

```mermaid
flowchart TD
    Start(["python main.py"]) --> Wait["wait_until_day_starts(): Poll GET /status (handles HTTP 409)"]
    Wait --> Sync["Initial Sync: GET /rooms & GET /bookings"]
    Sync --> Loop{"Day Running? (GET /status)"}
    Loop -- "Yes" --> Events["poll_events(): GET /events?after=cursor"]
    Events --> Arrive["_process_arrivals_and_relocations(): POST /assign"]
    Arrive --> Msg["_process_messages(): POST /reply (safety first, escalate rules)"]
    Msg --> Clean["_process_cleaning(): POST /clean (max 2 cleaners, unoccupied only)"]
    Clean --> Repair["_process_repairs(): POST /repair (1 repair person, safety first)"]
    Repair --> Reconcile["Periodic GET /rooms & GET /bookings sync"]
    Reconcile --> Loop
    Loop -- "finished=true" --> Summary["print_summary(): Log API success/failure & action counts"]
```

---

## Setup & Configuration

1. **Install dependencies**:
   ```powershell
   pip install -r requirements.txt
   ```

2. **Configure environment variables**:
   Copy `.env.example` to `.env` and set your private API key (never commit `.env`):
   ```ini
   HOTEL_API_KEY=your_private_api_key_here
   HOTEL_API_BASE_URL=https://ai-interview.azzurrohotels.com/api/hotel/v1
   HOTEL_POLL_INTERVAL_SECONDS=1.5
   HOTEL_MIN_REQUEST_INTERVAL=0.25
   HOTEL_LOG_LEVEL=INFO
   ```

---

## Commands

- **Check API connectivity & status**:
  ```powershell
  python main.py --status-check
  ```
- **Run the hotel day simulation** (start your practice or final day on the interview page, or run this right before clicking Start—it automatically waits on `HTTP 409` until the day begins):
  ```powershell
  python main.py
  ```
- **Run all automated unit & mock HTTP integration tests**:
  ```powershell
  python -m unittest -v test_hotel_system.py
  ```
- **Call API endpoints manually while a day is running** (useful for unexpected mid-day notices):
  ```powershell
  python manual_api.py rooms
  python manual_api.py bookings
  python manual_api.py assign BOOKING_ID 204
  python manual_api.py clean 102
  python manual_api.py repair 304
  python manual_api.py reply MSG_ID "Reply text" --topics question
  ```

---

## Implemented Assessment Rules

- **Rooms (20 rooms, 4 floors)**: `x01`/`x02` = `single`, `x03`/`x04` = `double`, `x05` = `family`. Guests can be upgraded to a larger room, never smaller. `step_free` (and ground-floor comments) always get Floor 1. Non-`step_free` guests avoid Floor 1 when higher floors are available.
- **Comments**: Parses floor requests, quiet/high-floor preferences, specific room numbers, children/crib/extra-bed upgrades, and accessibility requirements.
- **Cleaning**: Tracks up to **2 concurrent cleaners**, never cleans occupied or reserved rooms, and prioritizes waiting guest needs and oldest dirty rooms (well inside the 4-hour limit).
- **Messages & Repairs**:
  - Classifies all applicable topics (`room_problem`, `noise`, `late_arrival`, `early_checkin`, `refund`, `lost_property`, `safety`, `question`).
  - Sets `escalate=true` **only** for `refund` or `safety` (injury/danger); `false` otherwise.
  - **Never promises refunds** in reply text.
  - Replies once per `message_id` and dispatches the **1 repair person** (safety issues prioritized).
- **Notices**: Logs every `notice` prominently to stdout and `logs/notices.log`, parses room/floor closures or evacuations, blocks affected rooms, and relocates guests automatically.
- **Rate Limiting & Error Handling**: Enforces `<= 4 req/sec` client-side (under the 5 req/sec cap), retries transient `429`/`5xx`/connection errors safely, masks `Authorization` headers in logs, and tracks every API failure explicitly.
