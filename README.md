# Hotel Operations Simulation System

A beginner-friendly, single-file Python 3 application (`main.py`) that simulates one day of hotel operations using core Python data structures (`dict`, `list`, functions, loops, and conditionals) with both a **Tkinter Desktop UI** and a **Terminal CLI Menu**.

---

## Project Structure

- [`main.py`](main.py) — Complete application containing the hotel data models, core business logic, one-day simulation (`simulate_hotel_day`), daily report (`generate_daily_report`), Tkinter desktop UI (`launch_ui`), and terminal CLI (`run_cli`).
- [`project_explanation_script.txt`](project_explanation_script.txt) — Spoken interview walkthrough and Q&A guide explaining every function and design choice.
- [`README.md`](README.md) — Project documentation and operational workflow.

---

## Features

1. **Hotel Setup (10 Rooms)**:
   - Rooms `101`–`104`: `Standard` ($100/night)
   - Rooms `105`–`108`: `Deluxe` ($150/night)
   - Rooms `109`–`110`: `Suite` ($250/night)
   - Room statuses: `Available`, `Booked`, `Occupied`, `Cleaning`.
2. **Guest Management**: Register guests with name, phone number, assigned room, and billing fields; view all registered guests.
3. **Booking Management**: Book available rooms by room type, prevent double bookings (at both room and guest levels), and cancel bookings before check-in.
4. **Check-in & Check-out**: Check guests into `Booked` rooms (`Booked` -> `Occupied`), check guests out (`Occupied` -> `Cleaning`), and adjust room charges based on actual days stayed.
5. **Housekeeping**: Mark `Cleaning` rooms back to `Available`.
6. **Payment Management**: Calculate total bills (`room_charges + service_charges`), record valid payments, and track pending balances while blocking overpayments or non-positive amounts.
7. **Guest Requests**: Log `Room Cleaning`, `Food`, `Towels`, or `Maintenance` requests with optional service charges and mark them `Completed`.
8. **Complaint Management**: Register guest complaints with `Low`, `Medium`, or `High` priority and track `Pending` vs `Resolved` status.
9. **One-Day Hotel Simulation**: `simulate_hotel_day()` resets to a clean state and runs predefined morning, midday, afternoon, and evening events using the real core functions.
10. **Daily Report**: `generate_daily_report()` outputs room counts, bookings, check-ins, check-outs, total revenue, pending payments, guest requests, and pending complaints.
11. **Dual Interface**: Built-in Tkinter GUI (default) and 11-option CLI menu (`--cli`).

---

## Project Workflow

### 1. Application Entry & Mode Selection

```mermaid
flowchart TD
    Start(["Run main.py"]) --> CheckArg{"--cli flag passed?"}
    CheckArg -- "Yes" --> ResetCLI["reset_hotel_data()"] --> CLI["run_cli(): 11-Option Terminal Menu"]
    CheckArg -- "No (Default)" --> ResetUI["reset_hotel_data()"] --> UI["launch_ui(): Tkinter Desktop Window"]
    CLI --> Core["Core Hotel Functions (rooms, guests, bookings, requests, complaints, payments)"]
    UI --> Capture["capture_output() wraps Core Functions"] --> Core
    Core --> State["Live In-Memory Hotel State Updated"]
```

### 2. Guest Stay, Room Status & Billing Workflow

```mermaid
flowchart LR
    Avail["Room: Available"] -->|"book_room()"| Booked["Room: Booked / Booking: Booked"]
    Booked -->|"cancel_booking()"| Avail
    Booked -->|"check_in_guest() (adds room_charges)"| Occ["Room: Occupied / Booking: Checked-In"]
    Occ -->|"add_guest_request() (adds service_charges)"| Occ
    Occ -->|"make_payment() (reduces pending balance)"| Occ
    Occ -->|"check_out_guest() (adjusts days & bill)"| Clean["Room: Cleaning / Booking: Completed"]
    Clean -->|"make_payment() (settle remaining bill)"| Clean
    Clean -->|"mark_room_clean()"| Avail
```

### 3. One-Day Simulation Workflow (`simulate_hotel_day`)

```mermaid
flowchart TD
    S0["reset_hotel_data(): 10 Available Rooms"] --> S1["Morning: 5 Guests Added, 5 Rooms Booked, 3 Check-ins, 1 Cancellation"]
    S1 --> S2["Midday: Bob Checks Out of Room 105 -> Cleaning, Pays $150, Housekeeping -> Available"]
    S2 --> S3["Afternoon: Frank Books Room 105 & Checks In, 3 Guest Requests Added (2 Completed, 1 Pending)"]
    S3 --> S4["Evening: 2 Complaints Registered (1 Resolved, 1 Pending), Partial Payments Recorded"]
    S4 --> S5["generate_daily_report(): Revenue $750.00 | Pending $680.00 | 6 Available | 3 Occupied | 1 Booked"]
```

---

## How to Run

Requires **Python 3** (no external packages needed).

- **Launch the Tkinter Desktop UI (Default)**:
  ```powershell
  python main.py
  ```

- **Launch the Terminal CLI Menu**:
  ```powershell
  python main.py --cli
  ```

---

## Menu Options (`1`–`11`)

1. **View Rooms** — View all 10 rooms (and mark `Cleaning` rooms as `Available`)
2. **Add Guest** — Register a new guest or view all guests
3. **Book Room** — Book an available room by type, cancel a booking, or view bookings
4. **Check-in Guest** — Check a guest into their `Booked` room
5. **Check-out Guest** — Check a guest out, compute final room charges, and mark the room `Cleaning`
6. **Make Payment** — View a guest's bill breakdown and record a payment
7. **View Guest Requests** — View, add, or complete guest requests
8. **Register Complaint** — Register, view, or resolve complaints
9. **Simulate Hotel for One Day** — Run `simulate_hotel_day()` with consistent sample events
10. **Generate Daily Report** — Print the end-of-day operational and financial summary
11. **Exit** — Close the program
