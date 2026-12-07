# Document 1: client brief

# Lab booking — what we need

From: Thandi, Campus Operations

Hi,

Students keep fighting over the computer labs, especially before exams. Right now they write their names on a sheet stuck to the lab door, and half the time the sheet goes missing or people just ignore it.

We want something where students can book a computer in a lab ahead of time, so they know a seat is theirs when they arrive. It needs to work on their phones because nobody carries a laptop just to check this.

What we'd like:

- Students log in with their student number so we know who booked.
- They can see which times are free in each lab and grab one.
- If they can't make it, they should be able to cancel so someone else gets the seat.
- Nobody should be able to hog a lab. Maybe two hours at a time, max.
- Our admin staff need to see who booked what, and be able to close a lab for a day (exams, maintenance, that kind of thing).

We have three labs at the moment: Lab A, Lab B and Lab C. Each has around 30 computers.

It doesn't need to be fancy. It just needs to work and be easy. We'd love to have something to try with a few students soon.

Thanks!
Thandi


# Document 2: PM spec

# Lab Booking System — Product Spec v0.1

**Owner:** Project Manager
**Goal:** Replace the paper sign-up sheets on lab doors with an online booking system for campus computer labs.
**Target:** Pilot with a small group of students.

## Users

| Role | Description |
|---|---|
| Student | Books and cancels lab seats for themselves |
| Admin | Campus operations staff who manage labs and view bookings |

## User stories

| ID | Story | Priority |
|---|---|---|
| US-1 | As a student, I can log in so the system knows who I am | Must |
| US-2 | As a student, I can see the free slots for each lab for the next 7 days | Must |
| US-3 | As a student, I can book a free 1-hour slot | Must |
| US-4 | As a student, I can see my upcoming bookings | Must |
| US-5 | As a student, I can cancel a booking that hasn't started yet | Must |
| US-6 | As an admin, I can see all bookings for a lab on a given day | Must |
| US-7 | As an admin, I can close a lab for a date, which cancels the bookings on it | Should |
| US-8 | As a student, I get an email when my booking is cancelled by an admin | Could |

## Acceptance criteria

**US-3 Book a slot**
- A student can't book a slot that is already full.
- A student can't hold more than 2 bookings on the same day.
- A student can't book a slot in the past.
- After booking, the slot shows one fewer free seat.

**US-5 Cancel**
- Cancelling frees the seat immediately.
- A student can only cancel their own bookings.

**US-7 Close a lab**
- A closed lab shows no free slots for that date.
- Existing bookings on that date are cancelled.

## Business rules

- Labs are open 08:00–18:00, Monday to Friday.
- Slots are 1 hour long.
- Labs: Lab A, Lab B, Lab C, each with 30 seats.

## Out of scope for the pilot

- Payments
- Booking a specific computer (seats are counted, not assigned)
- Mobile app (web only)

## Milestones

1. Spec approved
2. Pilot build
3. Pilot with 20 students
4. Feedback and go/no-go


# Document 3: dev tasks

# lab-booking — dev tasks

Stack: FastAPI + SQLite (SQLAlchemy), React (Vite) frontend, pytest, Docker.

## DB
- [ ] `labs` (id, name, seats, is_active)
- [ ] `slots` (id, lab_id, start_time, end_time) — generate 30-min slots
- [ ] `bookings` (id, slot_id, user_id, created_at, cancelled_at)
- [ ] `users` (id, student_number, password_hash, is_admin)
- [ ] seed: Lab A/B/C, 30 seats each
- [ ] migrations (Alembic)

## API
- [ ] POST /auth/login → JWT
- [ ] GET /labs
- [ ] GET /labs/{id}/slots?date=YYYY-MM-DD → slots + free seat count
- [ ] POST /bookings {slot_id}
- [ ] DELETE /bookings/{id}
- [ ] GET /me/bookings
- [ ] GET /admin/bookings?lab_id=&date=
- [ ] POST /admin/labs/{id}/closures {date}

## Frontend
- [ ] login page
- [ ] lab + date picker, slot grid
- [ ] my bookings page w/ cancel
- [ ] admin bookings table + close lab button

## Infra
- [ ] Dockerfile + compose
- [ ] CI: pytest on PR
- [ ] .env for JWT secret

## Notes
- double booking → 409
- use UTC everywhere


