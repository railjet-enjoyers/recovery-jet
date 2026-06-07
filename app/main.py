import os
from random import choice, randint, random, sample

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.database import SessionLocal, reset_database
from app.models.appointment import Appointment
from app.models.client import Client
from app.models.customer import Customer
from app.models.recovery_call import RecoveryCall
from app.models.enums import CallDirection, RecoveryResult

from app.config import settings
from app.scoring import init_model
from db.seed_names import random_name
from app.routers import (
    appointments,
    clients,
    customers,
    fonio,
    health,
    insights,
    recovery_calls,
)


def create_app() -> FastAPI:
    app = FastAPI(title="RecoveryJet API", version="0.1.0")

    # API routers are registered first so they take precedence over the
    # catch-all static mount below.
    app.include_router(health.router, prefix="/api")
    app.include_router(clients.router, prefix="/api")
    app.include_router(customers.router, prefix="/api")
    app.include_router(appointments.router, prefix="/api")
    app.include_router(recovery_calls.router, prefix="/api")
    app.include_router(insights.router, prefix="/api")
    app.include_router(fonio.router, prefix="/api")
    app.include_router(fonio.calls_router, prefix="/api")

    @app.on_event("startup")
    def startup() -> None:
        reset_database()
        seed_mock_data()
        seed_demo_scenario()
        init_model()

    # Serve the built frontend (single-page app) when it exists. In dev, Vite
    # serves it at :5173 and this is skipped; in Docker the `frontend` service
    # builds it into the volume mounted at settings.client_dist_dir.
    dist = settings.client_dist_dir
    if os.path.isdir(dist):
        index_file = os.path.join(dist, "index.html")
        assets_dir = os.path.join(dist, "assets")
        if os.path.isdir(assets_dir):
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        # Catch-all: real files (favicon, video, …) are returned as-is; every
        # other path falls back to index.html so client-side routes like
        # /dashboard and /insights work on direct load / refresh.
        @app.get("/{full_path:path}")
        def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api"):
                raise HTTPException(status_code=404)
            candidate = os.path.join(dist, full_path)
            if full_path and os.path.isfile(candidate):
                return FileResponse(candidate)
            return FileResponse(index_file)

    return app


app = create_app()

TIMEZONE = ZoneInfo("Europe/Vienna")


def seed_mock_data() -> None:
    with SessionLocal() as db:
        # Prevent duplicate execution
        if db.query(Customer).count() >= 100:
            return

        # Create a demo client if none exists
        client = db.query(Client).first()

        if client is None:
            client = Client(
                name="Demo Client",
                minutes_saved=0,
            )
            db.add(client)
            db.flush()

        # Create 100 customers
        customers = []

        for i in range(1, 101):
            is_male = i % 2 == 0
            customer = Customer(
                name=random_name(is_male),
                salutation="Herr" if is_male else "Frau",
                birthdate=date(
                    1970 + (i % 30),
                    (i % 12) + 1,
                    (i % 28) + 1,
                ),
                flexibility=round(random(), 2),
                phone_number=None,
                agent_learnings=None,
                client_id=client.id,
            )

            customers.append(customer)

        db.add_all(customers)
        db.flush()

        # Build a dentist-practice calendar for every day in June: dense,
        # back-to-back 30-min slots aligned to the :00/:30 grid, with a midday
        # lunch break, a short Friday, and a closed weekend. Most slots are
        # booked (busy practice) with a few gaps and the odd cancellation so the
        # recovery flow + insights have realistic material to work with.
        appointments = []

        current_day = date(2026, 6, 1)
        end_day = date(2026, 6, 30)
        slot_minutes = 30
        lunch_start = time(12, 30)
        lunch_end = time(13, 30)

        while current_day <= end_day:
            weekday = current_day.weekday()
            if weekday >= 5:
                # Practice closed on the weekend (Sat/Sun).
                current_day += timedelta(days=1)
                continue

            open_time = time(9, 0)
            # Half-day on Friday, like many practices.
            close_time = time(13, 0) if weekday == 4 else time(17, 0)
            day_end = datetime.combine(current_day, close_time, tzinfo=TIMEZONE)
            lunch_from = datetime.combine(current_day, lunch_start, tzinfo=TIMEZONE)
            lunch_to = datetime.combine(current_day, lunch_end, tzinfo=TIMEZONE)

            # Collect every bookable 30-min slot for the day (skipping lunch).
            day_slots: list[tuple[datetime, datetime]] = []
            slot_start = datetime.combine(current_day, open_time, tzinfo=TIMEZONE)
            while slot_start < day_end:
                slot_end = slot_start + timedelta(minutes=slot_minutes)
                if slot_end > day_end:
                    break
                if not (lunch_from <= slot_start < lunch_to):
                    day_slots.append((slot_start, slot_end))
                slot_start = slot_end

            # A busy practice: leave only 0-3 slots free per day, book the rest.
            free_count = min(randint(0, 3), len(day_slots))
            free_idx = set(sample(range(len(day_slots)), free_count))

            for idx, (start, end) in enumerate(day_slots):
                if idx in free_idx:
                    continue
                # Cancellations so the recovery flow has candidates — kept clearly
                # higher than the number of recovered slots for the demo insights.
                cancelled = random() < 0.12
                appointments.append(
                    Appointment(
                        customer_id=choice(customers).id,
                        start_time=start,
                        end_time=end,
                        earliest_possible_date=current_day,
                        cancelled=cancelled,
                        recovering=False,
                    )
                )

            current_day += timedelta(days=1)

        db.add_all(appointments)
        db.flush()

        # Seed a handful of past recovery calls so the ranking's history-based
        # features (acceptance_rate, fatigue) and the callback-agent selection
        # have real data to work with in the demo.
        # Only ~1 in 6 prior calls accepted, so recovered slots stay well below the
        # number of cancellations in the demo insights.
        past_results = [
            RecoveryResult.denied,
            RecoveryResult.not_answered,
            RecoveryResult.voicemail,
            RecoveryResult.denied,
            RecoveryResult.hung_up,
            RecoveryResult.accepted,
        ]
        recovery_calls = []
        history_base = datetime(2026, 6, 1, 9, 0, tzinfo=TIMEZONE)
        for n, customer in enumerate(customers[:40]):
            appt = next(
                (a for a in appointments if a.customer_id == customer.id), None
            )
            if appt is None:
                continue
            # Give some customers multiple prior calls to build up fatigue.
            attempts = (n % 3) + 1
            for k in range(attempts):
                started = history_base + timedelta(days=n % 5, hours=k)
                recovery_calls.append(
                    RecoveryCall(
                        result=past_results[(n + k) % len(past_results)],
                        direction=CallDirection.outgoing,
                        start_time=started,
                        end_time=started + timedelta(minutes=2),
                        transcript=None,
                        summary=None,
                        appointment_id=appt.id,
                        customer_id=customer.id,
                    )
                )

        db.add_all(recovery_calls)
        db.commit()

        print(
            f"Inserted {len(customers)} customers, "
            f"{len(appointments)} appointments and "
            f"{len(recovery_calls)} recovery calls"
        )


def seed_demo_scenario() -> None:
    """Build the controllable live-call demo from DEMO_ROSTER (no-op if unset).

    Creates an isolated "Demo Live" client so the scripted call flow is easy to
    find and never tangled up with the 100 random seed customers. Layout:

      * One freed (already cancelled) slot early on day 1 — the slot to give away.
      * Each roster person gets a *later* appointment plus high flexibility, so
        the ranking offers them the earlier freed slot. Roster order is preserved
        in the ranking by spacing their appointments (earlier current appointment
        => larger advance => higher score) and nudging flexibility down the list.

    This backs the scripted demo:
      1. Recover -> calls roster[0]; they don't pick up (webhook: no-answer).
      2. Recover again -> roster[0] is skipped (already tried), calls roster[1];
         they decline (webhook: denied).
      3. Recover again -> calls roster[2]; they accept (webhook: accepted) and the
         freed slot turns green / their later appointment frees up.
      4. POST /fonio/slot-taken/{roster[0].id} -> calls the first person back with
         the callback agent to say it's "schon vergeben".
    """
    roster = settings.parsed_demo_roster()
    if not roster:
        return

    with SessionLocal() as db:
        existing = db.query(Client).filter(Client.name == "Demo Live").first()
        if existing is not None:
            return

        client = Client(name="Demo Live", minutes_saved=0)
        db.add(client)
        db.flush()

        # The freed slot: a cancelled appointment owned by a placeholder patient,
        # early on day 1 so it's clearly earlier than everyone's current slot.
        freed_owner = Customer(
            name="Storno (freier Slot)",
            salutation="Frau",
            birthdate=date(1980, 5, 5),
            flexibility=0.2,
            phone_number=None,
            client_id=client.id,
        )
        db.add(freed_owner)
        db.flush()

        freed_day = date(2026, 6, 8)
        freed_start = datetime.combine(freed_day, time(9, 0), tzinfo=TIMEZONE)
        freed_slot = Appointment(
            customer_id=freed_owner.id,
            start_time=freed_start,
            end_time=freed_start + timedelta(minutes=60),
            earliest_possible_date=freed_day,
            cancelled=True,
            recovering=False,
        )
        db.add(freed_slot)

        # Roster people: ranked in list order. Person at index 0 should rank
        # first, so both ranking signals favour lower indices — higher
        # flexibility AND a later current appointment (= larger advance from
        # moving up to the freed slot). Keeping both aligned makes the order
        # robust whether the model or the heuristic fallback is scoring.
        n = len(roster)
        demo_customers: list[Customer] = []
        for i, person in enumerate(roster):
            cust = Customer(
                name=person["name"],
                salutation="Herr" if i % 2 else "Frau",
                birthdate=date(1985 + i, 3, (i % 27) + 1),
                flexibility=round(max(0.6, 0.95 - i * 0.05), 2),
                phone_number=person["phone"],
                client_id=client.id,
            )
            demo_customers.append(cust)
        db.add_all(demo_customers)
        db.flush()

        demo_appts: list[Appointment] = []
        demo_durations = [45, 60, 30, 45]
        for i, cust in enumerate(demo_customers):
            # Current appointment is later for lower indices, so roster[0] gains
            # the most by moving up to the freed slot and ranks first. Spaced one
            # day apart, all comfortably after the freed slot.
            appt_day = freed_day + timedelta(days=2 + (n - 1 - i))
            appt_start = datetime.combine(appt_day, time(10, 0), tzinfo=TIMEZONE)
            dur = demo_durations[i % len(demo_durations)]
            demo_appts.append(
                Appointment(
                    customer_id=cust.id,
                    start_time=appt_start,
                    end_time=appt_start + timedelta(minutes=dur),
                    earliest_possible_date=freed_day,
                    cancelled=False,
                    recovering=False,
                )
            )
        db.add_all(demo_appts)
        db.commit()

        print(
            f"Demo scenario: client '{client.name}' with freed slot #{freed_slot.id} "
            f"and {n} roster candidates {[c.name for c in demo_customers]}"
        )