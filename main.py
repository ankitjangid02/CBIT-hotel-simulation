# Hotel Operations Simulation Program
# Built with simple Python 3 (functions, dictionaries, lists, loops, conditionals)

import io
import sys
from contextlib import redirect_stdout
import tkinter as tk
from tkinter import messagebox

# -------------------------------------------------------------------
# GLOBAL DATA STRUCTURES (hold the live hotel state)
# -------------------------------------------------------------------
rooms = {}
guests = {}
bookings = []
guest_requests = []
complaints = []
payments = []
stats = {}

next_guest_id = 1
next_booking_id = 1
next_request_id = 1
next_complaint_id = 1

ROOM_TYPES = ["Standard", "Deluxe", "Suite"]
REQUEST_TYPES = ["Room Cleaning", "Food", "Towels", "Maintenance"]
PRIORITIES = ["Low", "Medium", "High"]


# -------------------------------------------------------------------
# 1. HOTEL SETUP
# -------------------------------------------------------------------
def create_rooms():
    """Create and return a dictionary of 10 hotel rooms."""
    return {
        101: {"number": 101, "type": "Standard", "price": 100.0, "status": "Available"},
        102: {"number": 102, "type": "Standard", "price": 100.0, "status": "Available"},
        103: {"number": 103, "type": "Standard", "price": 100.0, "status": "Available"},
        104: {"number": 104, "type": "Standard", "price": 100.0, "status": "Available"},
        105: {"number": 105, "type": "Deluxe", "price": 150.0, "status": "Available"},
        106: {"number": 106, "type": "Deluxe", "price": 150.0, "status": "Available"},
        107: {"number": 107, "type": "Deluxe", "price": 150.0, "status": "Available"},
        108: {"number": 108, "type": "Deluxe", "price": 150.0, "status": "Available"},
        109: {"number": 109, "type": "Suite", "price": 250.0, "status": "Available"},
        110: {"number": 110, "type": "Suite", "price": 250.0, "status": "Available"},
    }


def reset_hotel_data():
    """Reset all hotel records to a clean starting state."""
    global rooms, guests, bookings, guest_requests, complaints, payments, stats
    global next_guest_id, next_booking_id, next_request_id, next_complaint_id

    rooms = create_rooms()
    guests = {}
    bookings = []
    guest_requests = []
    complaints = []
    payments = []
    stats = {
        "total_check_ins": 0,
        "total_check_outs": 0,
    }

    next_guest_id = 1
    next_booking_id = 1
    next_request_id = 1
    next_complaint_id = 1


# -------------------------------------------------------------------
# INPUT VALIDATION HELPERS
# -------------------------------------------------------------------
def get_int(prompt, min_val=None, max_val=None):
    """Prompt until the user enters a valid integer within optional bounds."""
    while True:
        raw = input(prompt).strip()
        try:
            value = int(raw)
        except ValueError:
            print("Invalid input. Please enter a whole number.")
            continue

        if min_val is not None and value < min_val:
            print(f"Please enter a number >= {min_val}.")
            continue
        if max_val is not None and value > max_val:
            print(f"Please enter a number <= {max_val}.")
            continue
        return value


def get_float(prompt, min_val=None, max_val=None):
    """Prompt until the user enters a valid decimal number within optional bounds."""
    while True:
        raw = input(prompt).strip()
        try:
            value = float(raw)
        except ValueError:
            print("Invalid input. Please enter a valid number.")
            continue

        if min_val is not None and value < min_val:
            print(f"Please enter an amount >= {min_val}.")
            continue
        if max_val is not None and value > max_val:
            print(f"Please enter an amount <= {max_val}.")
            continue
        return value


def get_text(prompt):
    """Prompt until the user enters non-empty text."""
    while True:
        text = input(prompt).strip()
        if text:
            return text
        print("Input cannot be empty. Please try again.")


# -------------------------------------------------------------------
# ROOM & HOUSEKEEPING FUNCTIONS
# -------------------------------------------------------------------
def view_rooms():
    """Display all hotel rooms and their current status."""
    print("\n--- HOTEL ROOMS ---")
    print(f"{'Room':<6} {'Type':<10} {'Price/Night':<13} {'Status':<12}")
    print("-" * 43)
    for room_no in sorted(rooms.keys()):
        room = rooms[room_no]
        print(
            f"{room['number']:<6} {room['type']:<10} "
            f"${room['price']:<12.2f} {room['status']:<12}"
        )


def get_available_rooms(room_type=None):
    """Return a list of room numbers that are currently Available."""
    available = []
    for room_no in sorted(rooms.keys()):
        room = rooms[room_no]
        if room["status"] == "Available":
            if room_type is None or room["type"].lower() == room_type.lower():
                available.append(room_no)
    return available


def mark_room_clean(room_number):
    """Change a room's status from Cleaning back to Available."""
    if room_number not in rooms:
        print(f"Error: Room {room_number} does not exist.")
        return False

    if rooms[room_number]["status"] != "Cleaning":
        print(f"Error: Room {room_number} is not waiting for cleaning.")
        return False

    rooms[room_number]["status"] = "Available"
    print(f"Housekeeping finished cleaning Room {room_number}. Status is now Available.")
    return True


# -------------------------------------------------------------------
# 2. GUEST MANAGEMENT
# -------------------------------------------------------------------
def add_guest(name, phone):
    """Register a new guest and return their assigned guest ID."""
    global next_guest_id

    guest_id = next_guest_id
    next_guest_id += 1

    guests[guest_id] = {
        "id": guest_id,
        "name": name,
        "phone": phone,
        "room": None,
        "room_charges": 0.0,
        "service_charges": 0.0,
        "paid_amount": 0.0,
    }
    print(f"Guest added: {name} (ID: {guest_id}, Phone: {phone})")
    return guest_id


def view_guests():
    """Display all registered guests and their billing summary."""
    print("\n--- REGISTERED GUESTS ---")
    if not guests:
        print("No guests registered yet.")
        return

    print(f"{'ID':<4} {'Name':<18} {'Phone':<13} {'Room':<8} {'Pending':<10}")
    print("-" * 57)
    for guest_id in sorted(guests.keys()):
        guest = guests[guest_id]
        room_display = str(guest["room"]) if guest["room"] is not None else "None"
        _, _, _, _, pending = get_guest_bill(guest_id)
        print(
            f"{guest['id']:<4} {guest['name']:<18} {guest['phone']:<13} "
            f"{room_display:<8} ${pending:<9.2f}"
        )


# -------------------------------------------------------------------
# 3. BOOKING MANAGEMENT
# -------------------------------------------------------------------
def find_active_booking_by_guest(guest_id):
    """Return the active (Booked or Checked-In) booking dict for a guest, or None."""
    for booking in bookings:
        if booking["guest_id"] == guest_id and booking["status"] in ("Booked", "Checked-In"):
            return booking
    return None


def find_booking_by_id(booking_id):
    """Return the booking dict matching booking_id, or None."""
    for booking in bookings:
        if booking["id"] == booking_id:
            return booking
    return None


def book_room(guest_id, room_number, days):
    """Book an available room for a guest and prevent double bookings."""
    global next_booking_id

    if guest_id not in guests:
        print(f"Error: Guest ID {guest_id} not found.")
        return None

    if room_number not in rooms:
        print(f"Error: Room {room_number} does not exist.")
        return None

    if days <= 0:
        print("Error: Number of days must be at least 1.")
        return None

    # Prevent a guest from holding two active rooms at the same time
    if guests[guest_id]["room"] is not None:
        print(
            f"Error: {guests[guest_id]['name']} already has Room {guests[guest_id]['room']}."
        )
        return None

    # Prevent double booking an unavailable room
    if rooms[room_number]["status"] != "Available":
        print(
            f"Error: Room {room_number} is currently {rooms[room_number]['status']} "
            "and cannot be booked."
        )
        return None

    booking_id = next_booking_id
    next_booking_id += 1

    rooms[room_number]["status"] = "Booked"
    guests[guest_id]["room"] = room_number

    booking = {
        "id": booking_id,
        "guest_id": guest_id,
        "room_number": room_number,
        "room_type": rooms[room_number]["type"],
        "days": days,
        "status": "Booked",  # Booked, Checked-In, Completed, Cancelled
    }
    bookings.append(booking)

    print(
        f"Booking #{booking_id} confirmed: {guests[guest_id]['name']} -> "
        f"Room {room_number} ({rooms[room_number]['type']}) for {days} day(s)."
    )
    return booking_id


def cancel_booking(booking_id):
    """Cancel a booking that has not checked in yet and free the room."""
    booking = find_booking_by_id(booking_id)
    if booking is None:
        print(f"Error: Booking #{booking_id} not found.")
        return False

    if booking["status"] != "Booked":
        print(
            f"Error: Booking #{booking_id} cannot be cancelled "
            f"(current status: {booking['status']})."
        )
        return False

    room_number = booking["room_number"]
    guest_id = booking["guest_id"]

    booking["status"] = "Cancelled"
    rooms[room_number]["status"] = "Available"
    guests[guest_id]["room"] = None

    print(
        f"Booking #{booking_id} cancelled for {guests[guest_id]['name']}. "
        f"Room {room_number} is now Available."
    )
    return True


def view_bookings():
    """Display all bookings."""
    print("\n--- BOOKINGS ---")
    if not bookings:
        print("No bookings recorded yet.")
        return

    print(f"{'ID':<4} {'Guest':<18} {'Room':<6} {'Type':<10} {'Days':<6} {'Status':<12}")
    print("-" * 60)
    for b in bookings:
        guest_name = guests[b["guest_id"]]["name"]
        print(
            f"{b['id']:<4} {guest_name:<18} {b['room_number']:<6} "
            f"{b['room_type']:<10} {b['days']:<6} {b['status']:<12}"
        )


# -------------------------------------------------------------------
# 4. CHECK-IN AND CHECK-OUT
# -------------------------------------------------------------------
def check_in_guest(booking_id):
    """Check a guest into their booked room."""
    booking = find_booking_by_id(booking_id)
    if booking is None:
        print(f"Error: Booking #{booking_id} not found.")
        return False

    if booking["status"] != "Booked":
        print(
            f"Error: Booking #{booking_id} cannot check in "
            f"(current status: {booking['status']})."
        )
        return False

    room_number = booking["room_number"]
    guest_id = booking["guest_id"]

    if rooms[room_number]["status"] != "Booked":
        print(f"Error: Room {room_number} is not in Booked status.")
        return False

    booking["status"] = "Checked-In"
    rooms[room_number]["status"] = "Occupied"
    stats["total_check_ins"] += 1

    # Add initial room charges based on booked days
    room_price = rooms[room_number]["price"]
    guests[guest_id]["room_charges"] += room_price * booking["days"]

    print(
        f"Check-in complete: {guests[guest_id]['name']} checked into "
        f"Room {room_number} for {booking['days']} day(s)."
    )
    return True


def check_out_guest(guest_id, actual_days):
    """Check a guest out, calculate room charges, and mark room as Cleaning."""
    if guest_id not in guests:
        print(f"Error: Guest ID {guest_id} not found.")
        return False

    if actual_days <= 0:
        print("Error: Number of days must be at least 1.")
        return False

    booking = find_active_booking_by_guest(guest_id)
    if booking is None or booking["status"] != "Checked-In":
        print(f"Error: {guests[guest_id]['name']} is not currently checked into a room.")
        return False

    room_number = booking["room_number"]
    room_price = rooms[room_number]["price"]

    # Adjust room charges if actual_days differs from originally booked days
    extra_days = actual_days - booking["days"]
    guests[guest_id]["room_charges"] += extra_days * room_price
    booking["days"] = actual_days
    booking["status"] = "Completed"

    # Change room status to Cleaning and unassign room from guest
    rooms[room_number]["status"] = "Cleaning"
    guests[guest_id]["room"] = None
    stats["total_check_outs"] += 1

    room_charges, service_charges, total_bill, paid, pending = get_guest_bill(guest_id)
    print(
        f"Check-out complete: {guests[guest_id]['name']} checked out of Room {room_number} "
        f"after {actual_days} day(s). Room {room_number} is now marked for Cleaning."
    )
    print(
        f"  Bill Summary -> Room: ${room_charges:.2f} | Services: ${service_charges:.2f} | "
        f"Total: ${total_bill:.2f} | Paid: ${paid:.2f} | Pending: ${pending:.2f}"
    )
    return True


# -------------------------------------------------------------------
# 5. PAYMENT MANAGEMENT
# -------------------------------------------------------------------
def get_guest_bill(guest_id):
    """Return (room_charges, service_charges, total_bill, paid_amount, pending_amount)."""
    guest = guests[guest_id]
    room_charges = guest["room_charges"]
    service_charges = guest["service_charges"]
    total_bill = room_charges + service_charges
    paid_amount = guest["paid_amount"]
    pending_amount = total_bill - paid_amount
    return room_charges, service_charges, total_bill, paid_amount, pending_amount


def make_payment(guest_id, amount):
    """Record a valid payment for a guest and prevent overpayments or invalid amounts."""
    if guest_id not in guests:
        print(f"Error: Guest ID {guest_id} not found.")
        return False

    if amount <= 0:
        print("Error: Payment amount must be greater than 0.")
        return False

    _, _, _, _, pending = get_guest_bill(guest_id)
    if pending <= 0:
        print(f"Error: {guests[guest_id]['name']} has no pending payments.")
        return False

    if amount > pending:
        print(
            f"Error: Payment (${amount:.2f}) exceeds pending balance (${pending:.2f})."
        )
        return False

    guests[guest_id]["paid_amount"] += amount
    payments.append({
        "guest_id": guest_id,
        "amount": amount,
    })

    remaining = pending - amount
    print(
        f"Payment recorded: {guests[guest_id]['name']} paid ${amount:.2f}. "
        f"Remaining balance: ${remaining:.2f}"
    )
    return True


# -------------------------------------------------------------------
# 6. GUEST REQUESTS
# -------------------------------------------------------------------
def add_guest_request(guest_id, request_type, service_charge=0.0):
    """Add a new guest request and optionally add a service charge to their bill."""
    global next_request_id

    if guest_id not in guests:
        print(f"Error: Guest ID {guest_id} not found.")
        return None

    if request_type not in REQUEST_TYPES:
        print(f"Error: Invalid request type '{request_type}'.")
        return None

    if service_charge < 0:
        print("Error: Service charge cannot be negative.")
        return None

    request_id = next_request_id
    next_request_id += 1

    room_number = guests[guest_id]["room"]
    guest_requests.append({
        "id": request_id,
        "guest_id": guest_id,
        "room_number": room_number,
        "type": request_type,
        "charge": service_charge,
        "status": "Pending",
    })

    if service_charge > 0:
        guests[guest_id]["service_charges"] += service_charge

    print(
        f"Request #{request_id} added for {guests[guest_id]['name']}: "
        f"{request_type} (Charge: ${service_charge:.2f}, Status: Pending)"
    )
    return request_id


def complete_guest_request(request_id):
    """Mark a guest request as Completed."""
    for req in guest_requests:
        if req["id"] == request_id:
            if req["status"] == "Completed":
                print(f"Request #{request_id} is already completed.")
                return False
            req["status"] = "Completed"
            print(f"Request #{request_id} ({req['type']}) marked as Completed.")
            return True

    print(f"Error: Request #{request_id} not found.")
    return False


def view_guest_requests():
    """Display all guest requests and their status."""
    print("\n--- GUEST REQUESTS ---")
    if not guest_requests:
        print("No guest requests yet.")
        return

    print(f"{'ID':<4} {'Guest':<18} {'Room':<6} {'Type':<15} {'Charge':<9} {'Status':<10}")
    print("-" * 66)
    for req in guest_requests:
        guest_name = guests[req["guest_id"]]["name"]
        room_str = str(req["room_number"]) if req["room_number"] is not None else "N/A"
        print(
            f"{req['id']:<4} {guest_name:<18} {room_str:<6} "
            f"{req['type']:<15} ${req['charge']:<8.2f} {req['status']:<10}"
        )


# -------------------------------------------------------------------
# 7. COMPLAINT MANAGEMENT
# -------------------------------------------------------------------
def register_complaint(guest_id, description, priority):
    """Register a new guest complaint."""
    global next_complaint_id

    if guest_id not in guests:
        print(f"Error: Guest ID {guest_id} not found.")
        return None

    if priority not in PRIORITIES:
        print(f"Error: Priority must be one of {PRIORITIES}.")
        return None

    complaint_id = next_complaint_id
    next_complaint_id += 1

    complaints.append({
        "id": complaint_id,
        "guest_id": guest_id,
        "description": description,
        "priority": priority,
        "status": "Pending",
    })

    print(
        f"Complaint #{complaint_id} registered by {guests[guest_id]['name']} "
        f"[{priority}]: {description}"
    )
    return complaint_id


def resolve_complaint(complaint_id):
    """Mark a complaint as Resolved."""
    for comp in complaints:
        if comp["id"] == complaint_id:
            if comp["status"] == "Resolved":
                print(f"Complaint #{complaint_id} is already resolved.")
                return False
            comp["status"] = "Resolved"
            print(f"Complaint #{complaint_id} marked as Resolved.")
            return True

    print(f"Error: Complaint #{complaint_id} not found.")
    return False


def view_complaints():
    """Display all complaints."""
    print("\n--- GUEST COMPLAINTS ---")
    if not complaints:
        print("No complaints registered yet.")
        return

    print(f"{'ID':<4} {'Guest':<18} {'Priority':<9} {'Status':<10} {'Description'}")
    print("-" * 70)
    for comp in complaints:
        guest_name = guests[comp["guest_id"]]["name"]
        print(
            f"{comp['id']:<4} {guest_name:<18} {comp['priority']:<9} "
            f"{comp['status']:<10} {comp['description']}"
        )


# -------------------------------------------------------------------
# 8. ONE-DAY HOTEL SIMULATION
# -------------------------------------------------------------------
def simulate_hotel_day():
    """Simulate a realistic day in the hotel using predefined sample events."""
    print("\n=========================================")
    print("   STARTING ONE-DAY HOTEL SIMULATION")
    print("=========================================")
    print("Resetting hotel to a fresh starting state for consistent simulation...\n")
    reset_hotel_data()

    print("[MORNING: Guest Arrivals, Bookings & Check-ins]")
    g1 = add_guest("Alice Johnson", "555-0101")
    g2 = add_guest("Bob Smith", "555-0102")
    g3 = add_guest("Carol Davis", "555-0103")
    g4 = add_guest("David Lee", "555-0104")
    g5 = add_guest("Eva Brown", "555-0105")

    b1 = book_room(g1, 101, 2)  # Standard ($100 x 2 = $200)
    b2 = book_room(g2, 105, 1)  # Deluxe   ($150 x 1 = $150)
    b3 = book_room(g3, 109, 3)  # Suite    ($250 x 3 = $750)
    book_room(g4, 102, 2)       # Standard (remains Booked, not checked in yet)
    b5 = book_room(g5, 106, 1)  # Deluxe   (will be cancelled)

    check_in_guest(b1)
    check_in_guest(b2)
    check_in_guest(b3)

    # Booking cancellation
    cancel_booking(b5)

    print("\n[MIDDAY: Check-out, Housekeeping & Payment]")
    check_out_guest(g2, 1)      # Bob checks out of Room 105 -> Cleaning
    make_payment(g2, 150.0)     # Bob pays full bill ($150)
    mark_room_clean(105)        # Housekeeping cleans Room 105 -> Available

    print("\n[AFTERNOON: New Arrival & Guest Requests]")
    g6 = add_guest("Frank Wilson", "555-0106")
    b6 = book_room(g6, 105, 2)  # Frank books freshly cleaned Room 105 ($150 x 2 = $300)
    check_in_guest(b6)

    req1 = add_guest_request(g1, "Food", 30.0)          # Alice orders food ($30)
    req2 = add_guest_request(g3, "Towels", 0.0)         # Carol asks for towels
    add_guest_request(g6, "Room Cleaning", 0.0)         # Frank asks for cleaning (stays Pending)

    complete_guest_request(req1)
    complete_guest_request(req2)

    print("\n[EVENING: Complaints & Payments]")
    comp1 = register_complaint(g3, "Air conditioner is noisy", "High")
    register_complaint(g6, "Wi-Fi signal is weak", "Medium")  # stays Pending
    resolve_complaint(comp1)

    make_payment(g1, 100.0)     # Alice pays $100 of $230 ($130 pending)
    make_payment(g3, 500.0)     # Carol pays $500 of $750 ($250 pending)

    print("\nSimulation finished! Generating daily report...")
    generate_daily_report()


# -------------------------------------------------------------------
# 9. DAILY REPORT
# -------------------------------------------------------------------
def generate_daily_report():
    """Calculate and display the end-of-day hotel summary report."""
    total_rooms = len(rooms)
    available_rooms = sum(1 for r in rooms.values() if r["status"] == "Available")
    occupied_rooms = sum(1 for r in rooms.values() if r["status"] == "Occupied")
    booked_rooms = sum(1 for r in rooms.values() if r["status"] == "Booked")
    cleaning_rooms = sum(1 for r in rooms.values() if r["status"] == "Cleaning")

    total_bookings = sum(1 for b in bookings if b["status"] != "Cancelled")
    total_check_ins = stats["total_check_ins"]
    total_check_outs = stats["total_check_outs"]

    total_revenue = sum(p["amount"] for p in payments)
    pending_payments = sum(get_guest_bill(gid)[4] for gid in guests)

    total_requests = len(guest_requests)
    completed_requests = sum(1 for r in guest_requests if r["status"] == "Completed")
    pending_complaints = sum(1 for c in complaints if c["status"] == "Pending")

    print("\n=========================================")
    print("           DAILY HOTEL REPORT")
    print("=========================================")
    print(f"Total rooms:           {total_rooms}")
    print(f"Available rooms:       {available_rooms}")
    print(f"Occupied rooms:        {occupied_rooms}")
    print(f"Booked rooms:          {booked_rooms}")
    print(f"Cleaning rooms:        {cleaning_rooms}")
    print("-" * 41)
    print(f"Total bookings:        {total_bookings}")
    print(f"Total check-ins:       {total_check_ins}")
    print(f"Total check-outs:      {total_check_outs}")
    print("-" * 41)
    print(f"Total revenue:         ${total_revenue:.2f}")
    print(f"Pending payments:      ${pending_payments:.2f}")
    print("-" * 41)
    print(f"Total guest requests:  {total_requests}")
    print(f"Completed requests:    {completed_requests}")
    print(f"Pending complaints:    {pending_complaints}")
    print("=========================================")


# -------------------------------------------------------------------
# 10. INTERACTIVE MENU HANDLERS
# -------------------------------------------------------------------
def handle_view_rooms():
    """Display rooms and optionally let staff mark Cleaning rooms as Available."""
    view_rooms()
    cleaning_rooms = [r["number"] for r in rooms.values() if r["status"] == "Cleaning"]
    if cleaning_rooms:
        print(f"\nRooms waiting for cleaning: {cleaning_rooms}")
        choice = input("Enter a room number to mark Available (or press Enter to go back): ").strip()
        if choice:
            try:
                mark_room_clean(int(choice))
            except ValueError:
                print("Invalid room number.")


def handle_add_guest():
    """Add a new guest or view existing guests."""
    print("\n1. Add New Guest")
    print("2. View Registered Guests")
    choice = get_int("Choose an option (1-2): ", 1, 2)

    if choice == 1:
        name = get_text("Enter guest name: ")
        phone = get_text("Enter phone number: ")
        add_guest(name, phone)
    else:
        view_guests()


def handle_book_room():
    """Book an available room by type, cancel a booking, or view bookings."""
    print("\n1. Book a Room")
    print("2. Cancel a Booking")
    print("3. View All Bookings")
    choice = get_int("Choose an option (1-3): ", 1, 3)

    if choice == 1:
        if not guests:
            print("Please add a guest first (Menu Option 2).")
            return

        view_guests()
        guest_id = get_int("Enter Guest ID: ", 1)
        if guest_id not in guests:
            print(f"Guest ID {guest_id} does not exist.")
            return

        print("\nSelect Room Type:")
        for idx, rtype in enumerate(ROOM_TYPES, start=1):
            print(f"{idx}. {rtype}")
        type_choice = get_int("Choose room type (1-3): ", 1, len(ROOM_TYPES))
        selected_type = ROOM_TYPES[type_choice - 1]

        available = get_available_rooms(selected_type)
        if not available:
            print(f"Sorry, no {selected_type} rooms are currently Available.")
            return

        print(f"\nAvailable {selected_type} rooms:")
        for room_no in available:
            print(f"  Room {room_no} - ${rooms[room_no]['price']:.2f}/night")

        room_number = get_int("Enter room number to book: ")
        if room_number not in available:
            print(f"Room {room_number} is not an available {selected_type} room.")
            return

        days = get_int("Enter number of days: ", 1)
        book_room(guest_id, room_number, days)

    elif choice == 2:
        active_bookings = [b for b in bookings if b["status"] == "Booked"]
        if not active_bookings:
            print("There are no cancellable bookings right now.")
            return
        view_bookings()
        booking_id = get_int("Enter Booking ID to cancel: ", 1)
        cancel_booking(booking_id)

    else:
        view_bookings()


def handle_check_in():
    """Check a guest into a booked room."""
    ready_bookings = [b for b in bookings if b["status"] == "Booked"]
    if not ready_bookings:
        print("\nNo bookings are currently waiting for check-in.")
        return

    print("\n--- BOOKINGS READY FOR CHECK-IN ---")
    for b in ready_bookings:
        guest_name = guests[b["guest_id"]]["name"]
        print(
            f"Booking #{b['id']} | Guest: {guest_name} | "
            f"Room {b['room_number']} ({b['room_type']}) | {b['days']} day(s)"
        )

    booking_id = get_int("Enter Booking ID to check in: ", 1)
    check_in_guest(booking_id)


def handle_check_out():
    """Check a guest out of an occupied room and calculate final charges."""
    checked_in_bookings = [b for b in bookings if b["status"] == "Checked-In"]
    if not checked_in_bookings:
        print("\nNo guests are currently checked in.")
        return

    print("\n--- CURRENTLY CHECKED-IN GUESTS ---")
    for b in checked_in_bookings:
        guest = guests[b["guest_id"]]
        print(
            f"Guest ID {guest['id']} | {guest['name']} | "
            f"Room {b['room_number']} | Booked {b['days']} day(s)"
        )

    guest_id = get_int("Enter Guest ID to check out: ", 1)
    if guest_id not in guests:
        print(f"Guest ID {guest_id} does not exist.")
        return

    days = get_int("Enter total number of days stayed: ", 1)
    check_out_guest(guest_id, days)


def handle_payment():
    """View guest bill and record a payment."""
    if not guests:
        print("\nNo guests registered yet.")
        return

    view_guests()
    guest_id = get_int("Enter Guest ID to view bill / make payment: ", 1)
    if guest_id not in guests:
        print(f"Guest ID {guest_id} does not exist.")
        return

    room_c, service_c, total, paid, pending = get_guest_bill(guest_id)
    print(f"\n--- BILL FOR {guests[guest_id]['name']} ---")
    print(f"Room Charges:    ${room_c:.2f}")
    print(f"Service Charges: ${service_c:.2f}")
    print(f"Total Bill:      ${total:.2f}")
    print(f"Paid Amount:     ${paid:.2f}")
    print(f"Pending Balance: ${pending:.2f}")

    if pending <= 0:
        print("This guest has no pending balance.")
        return

    amount = get_float("Enter payment amount: $", 0.01)
    make_payment(guest_id, amount)


def handle_requests():
    """View, add, or complete guest requests."""
    view_guest_requests()
    print("\n1. Add Guest Request")
    print("2. Mark Request as Completed")
    print("3. Back to Main Menu")
    choice = get_int("Choose an option (1-3): ", 1, 3)

    if choice == 1:
        if not guests:
            print("Please add a guest first.")
            return
        view_guests()
        guest_id = get_int("Enter Guest ID: ", 1)
        if guest_id not in guests:
            print(f"Guest ID {guest_id} does not exist.")
            return

        print("\nRequest Types:")
        for idx, rtype in enumerate(REQUEST_TYPES, start=1):
            print(f"{idx}. {rtype}")
        type_idx = get_int("Select request type (1-4): ", 1, len(REQUEST_TYPES))
        selected_type = REQUEST_TYPES[type_idx - 1]

        charge = get_float("Enter service charge ($0 if free): $", 0.0)
        add_guest_request(guest_id, selected_type, charge)

    elif choice == 2:
        pending_reqs = [r for r in guest_requests if r["status"] == "Pending"]
        if not pending_reqs:
            print("No pending requests to complete.")
            return
        req_id = get_int("Enter Request ID to mark Completed: ", 1)
        complete_guest_request(req_id)


def handle_complaints():
    """Register, view, or resolve guest complaints."""
    print("\n1. Register New Complaint")
    print("2. View All Complaints")
    print("3. Mark Complaint as Resolved")
    print("4. Back to Main Menu")
    choice = get_int("Choose an option (1-4): ", 1, 4)

    if choice == 1:
        if not guests:
            print("Please add a guest first.")
            return
        view_guests()
        guest_id = get_int("Enter Guest ID: ", 1)
        if guest_id not in guests:
            print(f"Guest ID {guest_id} does not exist.")
            return

        description = get_text("Enter complaint description: ")
        print("\nPriority Levels:")
        for idx, prio in enumerate(PRIORITIES, start=1):
            print(f"{idx}. {prio}")
        prio_idx = get_int("Select priority (1-3): ", 1, len(PRIORITIES))
        register_complaint(guest_id, description, PRIORITIES[prio_idx - 1])

    elif choice == 2:
        view_complaints()

    elif choice == 3:
        pending_comps = [c for c in complaints if c["status"] == "Pending"]
        if not pending_comps:
            print("No pending complaints to resolve.")
            return
        view_complaints()
        comp_id = get_int("Enter Complaint ID to resolve: ", 1)
        resolve_complaint(comp_id)


def display_menu():
    """Print the main hotel operations menu."""
    print("\n========= HOTEL OPERATIONS MENU =========")
    print("1. View Rooms")
    print("2. Add Guest")
    print("3. Book Room")
    print("4. Check-in Guest")
    print("5. Check-out Guest")
    print("6. Make Payment")
    print("7. View Guest Requests")
    print("8. Register Complaint")
    print("9. Simulate Hotel for One Day")
    print("10. Generate Daily Report")
    print("11. Exit")
    print("=========================================")


def run_cli():
    """Run the text-based interactive menu in the terminal."""
    reset_hotel_data()
    print("Welcome to the Hotel Operations System!")

    while True:
        display_menu()
        choice = get_int("Enter your choice (1-11): ", 1, 11)

        if choice == 1:
            handle_view_rooms()
        elif choice == 2:
            handle_add_guest()
        elif choice == 3:
            handle_book_room()
        elif choice == 4:
            handle_check_in()
        elif choice == 5:
            handle_check_out()
        elif choice == 6:
            handle_payment()
        elif choice == 7:
            handle_requests()
        elif choice == 8:
            handle_complaints()
        elif choice == 9:
            simulate_hotel_day()
        elif choice == 10:
            generate_daily_report()
        elif choice == 11:
            print("Thank you for using the Hotel Operations System. Goodbye!")
            break


# -------------------------------------------------------------------
# 11. SIMPLE TKINTER UI (no classes, pure functions)
# -------------------------------------------------------------------
STATUS_COLORS = {
    "Available": "#d4edda",  # soft green
    "Booked": "#fff3cd",     # soft amber
    "Occupied": "#f8d7da",   # soft red
    "Cleaning": "#e2d9f3",   # soft purple
}


def capture_output(func, *args):
    """Run a core hotel function and return (result, printed_text)."""
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        result = func(*args)
    return result, buffer.getvalue()


def launch_ui():
    """Launch the beginner-friendly Tkinter desktop UI."""
    reset_hotel_data()

    root = tk.Tk()
    root.title("Hotel Operations System")
    root.geometry("1040x680")
    root.configure(bg="#f4f6f9")

    # Top header & live summary bar
    header = tk.Frame(root, bg="#1f3a5f", padx=16, pady=10)
    header.pack(fill="x")
    tk.Label(
        header,
        text="Hotel Operations Management System",
        font=("Segoe UI", 15, "bold"),
        bg="#1f3a5f",
        fg="white",
    ).pack(side="left")

    summary_var = tk.StringVar()
    tk.Label(
        header,
        textvariable=summary_var,
        font=("Segoe UI", 10),
        bg="#1f3a5f",
        fg="#dce6f2",
    ).pack(side="right")

    # Main split container: left menu buttons, right room grid + output log
    body = tk.Frame(root, bg="#f4f6f9", padx=12, pady=12)
    body.pack(fill="both", expand=True)

    sidebar = tk.Frame(body, bg="#f4f6f9", width=210)
    sidebar.pack(side="left", fill="y", padx=(0, 12))

    content = tk.Frame(body, bg="#f4f6f9")
    content.pack(side="right", fill="both", expand=True)

    # Room status grid (10 room cards, 5 per row)
    rooms_frame = tk.LabelFrame(
        content,
        text="Live Room Status (Click a 'Cleaning' room to mark Available)",
        font=("Segoe UI", 10, "bold"),
        bg="#ffffff",
        padx=10,
        pady=8,
    )
    rooms_frame.pack(fill="x", pady=(0, 10))

    room_buttons = {}

    # Output / Log panel
    log_frame = tk.LabelFrame(
        content,
        text="Details & Activity Log",
        font=("Segoe UI", 10, "bold"),
        bg="#ffffff",
        padx=8,
        pady=8,
    )
    log_frame.pack(fill="both", expand=True)

    log_box = tk.Text(
        log_frame,
        font=("Consolas", 10),
        bg="#fbfcfe",
        fg="#1e293b",
        wrap="word",
        state="disabled",
    )
    scrollbar = tk.Scrollbar(log_frame, command=log_box.yview)
    log_box.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    log_box.pack(side="left", fill="both", expand=True)

    def show_output(text, clear=False):
        """Display text in the UI output panel."""
        log_box.configure(state="normal")
        if clear:
            log_box.delete("1.0", tk.END)
        log_box.insert(tk.END, text)
        log_box.see(tk.END)
        log_box.configure(state="disabled")

    def on_room_click(room_no):
        """Handle clicking a room card; clean room if status is Cleaning."""
        room = rooms[room_no]
        if room["status"] == "Cleaning":
            if messagebox.askyesno("Housekeeping", f"Mark Room {room_no} as Available?"):
                _, out = capture_output(mark_room_clean, room_no)
                show_output(out)
                refresh_ui()
        else:
            messagebox.showinfo(
                f"Room {room_no}",
                f"Room {room_no} ({room['type']})\n"
                f"Price: ${room['price']:.2f}/night\n"
                f"Status: {room['status']}",
            )

    def refresh_ui():
        """Refresh the live summary bar and all 10 room cards."""
        avail = sum(1 for r in rooms.values() if r["status"] == "Available")
        occ = sum(1 for r in rooms.values() if r["status"] == "Occupied")
        booked = sum(1 for r in rooms.values() if r["status"] == "Booked")
        clean = sum(1 for r in rooms.values() if r["status"] == "Cleaning")
        revenue = sum(p["amount"] for p in payments)
        pending = sum(get_guest_bill(gid)[4] for gid in guests)

        summary_var.set(
            f"Available: {avail}  |  Occupied: {occ}  |  Booked: {booked}  |  "
            f"Cleaning: {clean}  |  Revenue: ${revenue:.2f}  |  Pending: ${pending:.2f}"
        )

        for room_no, btn in room_buttons.items():
            room = rooms[room_no]
            color = STATUS_COLORS.get(room["status"], "#ffffff")
            btn.configure(
                text=f"Room {room['number']}\n{room['type']} (${room['price']:.0f})\n[{room['status']}]",
                bg=color,
            )

    # Create the 10 room cards in a 2x5 grid
    for idx, room_no in enumerate(sorted(rooms.keys())):
        row, col = divmod(idx, 5)
        btn = tk.Button(
            rooms_frame,
            width=16,
            height=3,
            font=("Segoe UI", 9, "bold"),
            relief="groove",
            command=lambda rn=room_no: on_room_click(rn),
        )
        btn.grid(row=row, column=col, padx=5, pady=5, sticky="ew")
        rooms_frame.grid_columnconfigure(col, weight=1)
        room_buttons[room_no] = btn

    # --- UI Action Handlers ---
    def ui_view_rooms():
        _, out = capture_output(view_rooms)
        show_output(out, clear=True)

    def ui_add_guest():
        _, out = capture_output(view_guests)
        show_output(out, clear=True)

        win = tk.Toplevel(root)
        win.title("Add Guest")
        win.geometry("320x190")
        win.grab_set()

        tk.Label(win, text="Guest Name:").pack(anchor="w", padx=15, pady=(12, 2))
        name_entry = tk.Entry(win, width=32)
        name_entry.pack(padx=15)

        tk.Label(win, text="Phone Number:").pack(anchor="w", padx=15, pady=(10, 2))
        phone_entry = tk.Entry(win, width=32)
        phone_entry.pack(padx=15)

        def submit():
            name = name_entry.get().strip()
            phone = phone_entry.get().strip()
            if not name or not phone:
                messagebox.showerror("Error", "Name and phone number are required.", parent=win)
                return
            _, msg = capture_output(add_guest, name, phone)
            show_output("\n" + msg)
            refresh_ui()
            win.destroy()

        tk.Button(win, text="Add Guest", bg="#1f3a5f", fg="white", command=submit).pack(pady=15)

    def ui_book_room():
        _, out = capture_output(view_bookings)
        show_output(out, clear=True)

        if not guests:
            messagebox.showinfo("Book Room", "No guests registered yet.\nPlease add a guest first.")
            return

        win = tk.Toplevel(root)
        win.title("Book / Cancel Room")
        win.geometry("380x360")
        win.grab_set()

        tk.Label(win, text="Book a Room", font=("Segoe UI", 10, "bold")).pack(pady=(10, 4))

        guest_options = [f"{gid}: {guests[gid]['name']}" for gid in sorted(guests.keys())]
        guest_var = tk.StringVar(value=guest_options[0])
        tk.Label(win, text="Select Guest:").pack(anchor="w", padx=20)
        tk.OptionMenu(win, guest_var, *guest_options).pack(fill="x", padx=20, pady=2)

        type_var = tk.StringVar(value=ROOM_TYPES[0])
        tk.Label(win, text="Room Type:").pack(anchor="w", padx=20, pady=(6, 0))
        tk.OptionMenu(win, type_var, *ROOM_TYPES).pack(fill="x", padx=20, pady=2)

        room_var = tk.StringVar()
        tk.Label(win, text="Available Room:").pack(anchor="w", padx=20, pady=(6, 0))
        room_menu = tk.OptionMenu(win, room_var, "None")
        room_menu.pack(fill="x", padx=20, pady=2)

        def update_available_rooms(*_):
            avail = get_available_rooms(type_var.get())
            menu = room_menu["menu"]
            menu.delete(0, "end")
            if avail:
                for rn in avail:
                    label = f"{rn} (${rooms[rn]['price']:.0f}/night)"
                    menu.add_command(label=label, command=lambda v=label: room_var.set(v))
                room_var.set(f"{avail[0]} (${rooms[avail[0]]['price']:.0f}/night)")
            else:
                room_var.set("No rooms available")

        type_var.trace_add("write", update_available_rooms)
        update_available_rooms()

        tk.Label(win, text="Number of Days:").pack(anchor="w", padx=20, pady=(6, 0))
        days_entry = tk.Entry(win)
        days_entry.insert(0, "1")
        days_entry.pack(fill="x", padx=20, pady=2)

        def submit_booking():
            gid = int(guest_var.get().split(":")[0])
            if room_var.get() == "No rooms available":
                messagebox.showerror("Error", "No available rooms of that type.", parent=win)
                return
            room_no = int(room_var.get().split()[0])
            try:
                days = int(days_entry.get().strip())
            except ValueError:
                messagebox.showerror("Error", "Days must be a whole number.", parent=win)
                return
            bid, msg = capture_output(book_room, gid, room_no, days)
            if bid is None:
                messagebox.showerror("Booking Error", msg.strip(), parent=win)
                return
            show_output("\n" + msg)
            refresh_ui()
            win.destroy()

        tk.Button(win, text="Confirm Booking", bg="#1f3a5f", fg="white", command=submit_booking).pack(pady=10)

        # Cancel Booking section
        cancellable = [b for b in bookings if b["status"] == "Booked"]
        if cancellable:
            tk.Label(win, text="Cancel Existing Booking", font=("Segoe UI", 10, "bold")).pack(pady=(6, 2))
            cancel_opts = [
                f"#{b['id']} - {guests[b['guest_id']]['name']} (Room {b['room_number']})"
                for b in cancellable
            ]
            cancel_var = tk.StringVar(value=cancel_opts[0])
            tk.OptionMenu(win, cancel_var, *cancel_opts).pack(fill="x", padx=20, pady=2)

            def submit_cancel():
                bid = int(cancel_var.get().split()[0].lstrip("#"))
                ok, msg = capture_output(cancel_booking, bid)
                if not ok:
                    messagebox.showerror("Error", msg.strip(), parent=win)
                    return
                show_output("\n" + msg)
                refresh_ui()
                win.destroy()

            tk.Button(win, text="Cancel Selected Booking", bg="#b45309", fg="white", command=submit_cancel).pack(pady=6)

    def ui_check_in():
        ready = [b for b in bookings if b["status"] == "Booked"]
        if not ready:
            messagebox.showinfo("Check-in", "No bookings are waiting for check-in.")
            return

        win = tk.Toplevel(root)
        win.title("Check-in Guest")
        win.geometry("350x170")
        win.grab_set()

        opts = [
            f"#{b['id']} - {guests[b['guest_id']]['name']} (Room {b['room_number']}, {b['days']}d)"
            for b in ready
        ]
        sel_var = tk.StringVar(value=opts[0])
        tk.Label(win, text="Select Booking to Check In:").pack(anchor="w", padx=20, pady=(15, 4))
        tk.OptionMenu(win, sel_var, *opts).pack(fill="x", padx=20)

        def submit():
            bid = int(sel_var.get().split()[0].lstrip("#"))
            ok, msg = capture_output(check_in_guest, bid)
            if not ok:
                messagebox.showerror("Error", msg.strip(), parent=win)
                return
            show_output("\n" + msg)
            refresh_ui()
            win.destroy()

        tk.Button(win, text="Check In", bg="#1f3a5f", fg="white", command=submit).pack(pady=18)

    def ui_check_out():
        checked_in = [b for b in bookings if b["status"] == "Checked-In"]
        if not checked_in:
            messagebox.showinfo("Check-out", "No guests are currently checked in.")
            return

        win = tk.Toplevel(root)
        win.title("Check-out Guest")
        win.geometry("350x210")
        win.grab_set()

        opts = [
            f"{b['guest_id']}: {guests[b['guest_id']]['name']} (Room {b['room_number']}, Booked {b['days']}d)"
            for b in checked_in
        ]
        sel_var = tk.StringVar(value=opts[0])
        tk.Label(win, text="Select Guest to Check Out:").pack(anchor="w", padx=20, pady=(15, 4))
        tk.OptionMenu(win, sel_var, *opts).pack(fill="x", padx=20)

        tk.Label(win, text="Actual Days Stayed:").pack(anchor="w", padx=20, pady=(10, 2))
        days_entry = tk.Entry(win)
        days_entry.insert(0, str(checked_in[0]["days"]))
        days_entry.pack(fill="x", padx=20)

        def update_days(*_):
            gid = int(sel_var.get().split(":")[0])
            active = find_active_booking_by_guest(gid)
            if active:
                days_entry.delete(0, tk.END)
                days_entry.insert(0, str(active["days"]))

        sel_var.trace_add("write", update_days)

        def submit():
            gid = int(sel_var.get().split(":")[0])
            try:
                days = int(days_entry.get().strip())
            except ValueError:
                messagebox.showerror("Error", "Days must be a whole number.", parent=win)
                return
            ok, msg = capture_output(check_out_guest, gid, days)
            if not ok:
                messagebox.showerror("Error", msg.strip(), parent=win)
                return
            show_output("\n" + msg)
            refresh_ui()
            win.destroy()

        tk.Button(win, text="Check Out", bg="#1f3a5f", fg="white", command=submit).pack(pady=16)

    def ui_make_payment():
        if not guests:
            messagebox.showinfo("Payment", "No guests registered yet.")
            return

        win = tk.Toplevel(root)
        win.title("Make Payment")
        win.geometry("360x260")
        win.grab_set()

        opts = [f"{gid}: {guests[gid]['name']}" for gid in sorted(guests.keys())]
        guest_var = tk.StringVar(value=opts[0])
        bill_var = tk.StringVar()

        tk.Label(win, text="Select Guest:").pack(anchor="w", padx=20, pady=(12, 2))
        tk.OptionMenu(win, guest_var, *opts).pack(fill="x", padx=20)
        tk.Label(win, textvariable=bill_var, justify="left", font=("Consolas", 9)).pack(anchor="w", padx=20, pady=8)

        def update_bill(*_):
            gid = int(guest_var.get().split(":")[0])
            rc, sc, tot, paid, pend = get_guest_bill(gid)
            bill_var.set(
                f"Room: ${rc:.2f} | Services: ${sc:.2f}\n"
                f"Total: ${tot:.2f} | Paid: ${paid:.2f} | Pending: ${pend:.2f}"
            )

        guest_var.trace_add("write", update_bill)
        update_bill()

        tk.Label(win, text="Payment Amount ($):").pack(anchor="w", padx=20)
        amt_entry = tk.Entry(win)
        amt_entry.pack(fill="x", padx=20, pady=4)

        def submit():
            gid = int(guest_var.get().split(":")[0])
            try:
                amt = float(amt_entry.get().strip())
            except ValueError:
                messagebox.showerror("Error", "Please enter a valid dollar amount.", parent=win)
                return
            ok, msg = capture_output(make_payment, gid, amt)
            if not ok:
                messagebox.showerror("Payment Error", msg.strip(), parent=win)
                return
            show_output("\n" + msg)
            refresh_ui()
            win.destroy()

        tk.Button(win, text="Record Payment", bg="#1f3a5f", fg="white", command=submit).pack(pady=12)

    def ui_requests():
        _, out = capture_output(view_guest_requests)
        show_output(out, clear=True)

        if not guests:
            messagebox.showinfo("Guest Requests", "Please add a guest or run the simulation first.")
            return

        win = tk.Toplevel(root)
        win.title("Guest Requests")
        win.geometry("370x330")
        win.grab_set()

        tk.Label(win, text="Add New Request", font=("Segoe UI", 10, "bold")).pack(pady=(10, 2))
        opts = [f"{gid}: {guests[gid]['name']}" for gid in sorted(guests.keys())]
        guest_var = tk.StringVar(value=opts[0])
        tk.OptionMenu(win, guest_var, *opts).pack(fill="x", padx=20, pady=2)

        type_var = tk.StringVar(value=REQUEST_TYPES[0])
        tk.OptionMenu(win, type_var, *REQUEST_TYPES).pack(fill="x", padx=20, pady=2)

        tk.Label(win, text="Service Charge ($0 if free):").pack(anchor="w", padx=20, pady=(4, 0))
        charge_entry = tk.Entry(win)
        charge_entry.insert(0, "0")
        charge_entry.pack(fill="x", padx=20, pady=2)

        def submit_add():
            gid = int(guest_var.get().split(":")[0])
            try:
                charge = float(charge_entry.get().strip())
            except ValueError:
                messagebox.showerror("Error", "Charge must be a valid number.", parent=win)
                return
            rid, msg = capture_output(add_guest_request, gid, type_var.get(), charge)
            if rid is None:
                messagebox.showerror("Error", msg.strip(), parent=win)
                return
            show_output("\n" + msg)
            refresh_ui()
            win.destroy()

        tk.Button(win, text="Add Request", bg="#1f3a5f", fg="white", command=submit_add).pack(pady=8)

        pending_reqs = [r for r in guest_requests if r["status"] == "Pending"]
        if pending_reqs:
            tk.Label(win, text="Complete Pending Request", font=("Segoe UI", 10, "bold")).pack(pady=(8, 2))
            req_opts = [
                f"#{r['id']} - {guests[r['guest_id']]['name']}: {r['type']}"
                for r in pending_reqs
            ]
            req_var = tk.StringVar(value=req_opts[0])
            tk.OptionMenu(win, req_var, *req_opts).pack(fill="x", padx=20, pady=2)

            def submit_complete():
                rid = int(req_var.get().split()[0].lstrip("#"))
                _, msg = capture_output(complete_guest_request, rid)
                show_output("\n" + msg)
                refresh_ui()
                win.destroy()

            tk.Button(win, text="Mark Completed", bg="#15803d", fg="white", command=submit_complete).pack(pady=8)

    def ui_complaints():
        _, out = capture_output(view_complaints)
        show_output(out, clear=True)

        if not guests:
            messagebox.showinfo("Complaints", "Please add a guest or run the simulation first.")
            return

        win = tk.Toplevel(root)
        win.title("Guest Complaints")
        win.geometry("380x350")
        win.grab_set()

        tk.Label(win, text="Register Complaint", font=("Segoe UI", 10, "bold")).pack(pady=(10, 2))
        opts = [f"{gid}: {guests[gid]['name']}" for gid in sorted(guests.keys())]
        guest_var = tk.StringVar(value=opts[0])
        tk.OptionMenu(win, guest_var, *opts).pack(fill="x", padx=20, pady=2)

        prio_var = tk.StringVar(value=PRIORITIES[1])
        tk.OptionMenu(win, prio_var, *PRIORITIES).pack(fill="x", padx=20, pady=2)

        tk.Label(win, text="Description:").pack(anchor="w", padx=20, pady=(4, 0))
        desc_entry = tk.Entry(win)
        desc_entry.pack(fill="x", padx=20, pady=2)

        def submit_add():
            gid = int(guest_var.get().split(":")[0])
            desc = desc_entry.get().strip()
            if not desc:
                messagebox.showerror("Error", "Please enter a complaint description.", parent=win)
                return
            _, msg = capture_output(register_complaint, gid, desc, prio_var.get())
            show_output("\n" + msg)
            refresh_ui()
            win.destroy()

        tk.Button(win, text="Register Complaint", bg="#1f3a5f", fg="white", command=submit_add).pack(pady=8)

        pending_comps = [c for c in complaints if c["status"] == "Pending"]
        if pending_comps:
            tk.Label(win, text="Resolve Pending Complaint", font=("Segoe UI", 10, "bold")).pack(pady=(8, 2))
            comp_opts = [
                f"#{c['id']} - [{c['priority']}] {guests[c['guest_id']]['name']}"
                for c in pending_comps
            ]
            comp_var = tk.StringVar(value=comp_opts[0])
            tk.OptionMenu(win, comp_var, *comp_opts).pack(fill="x", padx=20, pady=2)

            def submit_resolve():
                cid = int(comp_var.get().split()[0].lstrip("#"))
                _, msg = capture_output(resolve_complaint, cid)
                show_output("\n" + msg)
                refresh_ui()
                win.destroy()

            tk.Button(win, text="Mark Resolved", bg="#15803d", fg="white", command=submit_resolve).pack(pady=8)

    def ui_simulate():
        _, out = capture_output(simulate_hotel_day)
        show_output(out, clear=True)
        refresh_ui()

    def ui_report():
        _, out = capture_output(generate_daily_report)
        show_output(out, clear=True)
        refresh_ui()

    # Sidebar buttons matching all 11 menu options
    menu_buttons = [
        ("1. View Rooms", ui_view_rooms, "#2c5282"),
        ("2. Add / View Guests", ui_add_guest, "#2c5282"),
        ("3. Book / Cancel Room", ui_book_room, "#2c5282"),
        ("4. Check-in Guest", ui_check_in, "#2c5282"),
        ("5. Check-out Guest", ui_check_out, "#2c5282"),
        ("6. Make Payment", ui_make_payment, "#2c5282"),
        ("7. Guest Requests", ui_requests, "#2c5282"),
        ("8. Complaints", ui_complaints, "#2c5282"),
        ("9. Simulate One Day", ui_simulate, "#15803d"),
        ("10. Daily Report", ui_report, "#0f766e"),
        ("11. Exit", root.destroy, "#991b1b"),
    ]

    for label, cmd, bg_color in menu_buttons:
        tk.Button(
            sidebar,
            text=label,
            command=cmd,
            font=("Segoe UI", 10, "bold"),
            bg=bg_color,
            fg="white",
            anchor="w",
            padx=12,
            pady=7,
            relief="flat",
            cursor="hand2",
        ).pack(fill="x", pady=3)

    refresh_ui()
    show_output(
        "Welcome to the Hotel Operations System!\n"
        "Use the buttons on the left to manage rooms, guests, bookings, payments, requests, and complaints.\n"
        "Click '9. Simulate One Day' to run a full realistic hotel day immediately.\n",
        clear=True,
    )
    root.mainloop()


def main():
    """Start the Tkinter UI by default, or the CLI menu if '--cli' is passed."""
    if "--cli" in sys.argv:
        run_cli()
    else:
        launch_ui()


if __name__ == "__main__":
    main()
