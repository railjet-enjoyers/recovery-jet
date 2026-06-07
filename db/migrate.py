"""Plain-SQL migration runner for RecoveryJet.

Applies every ``db/migrations/*.sql`` file (sorted by filename) that has not yet
been recorded in the ``schema_migrations`` table. Idempotent and re-runnable.

Reads the connection string from ``DATABASE_URL``. Locally, run it with the env
file loaded::

    uv run --env-file .env python db/migrate.py

Pass ``--seed`` to also insert mock data (a demo client plus customers,
appointments and past recovery calls) once the schema is up to date::

    uv run --env-file .env python db/migrate.py --seed

Seeding is idempotent: it is skipped when the ``customer`` table already has
rows. In Docker Compose the variable is injected by the ``migrate`` service.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg

# Same-directory module; resolves because db/migrate.py is run as a script
# (its own directory is on sys.path).
from seed_names import random_name

MIGRATIONS_DIR = Path(__file__).parent / "migrations"

# Mock-data tunables -------------------------------------------------------
TIMEZONE = ZoneInfo("Europe/Vienna")
NUM_CUSTOMERS = 25
SEED_START = date(2026, 6, 1)  # mock data spans every day in June
SEED_END = date(2026, 6, 30)
SLOT_MINUTES = 30  # uniform 30-min slots so every start lands on :00/:30
PAST_RESULTS = ("accepted", "denied", "not_answered", "voicemail")


def get_dsn() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("error: DATABASE_URL is not set")
    # SQLAlchemy uses the "postgresql+psycopg://" dialect form; psycopg wants a
    # plain libpq URL.
    return url.replace("+psycopg", "")


def apply_migrations(conn: psycopg.Connection) -> None:
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not files:
        print("no migration files found")
        return

    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version    TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        conn.commit()
        cur.execute("SELECT version FROM schema_migrations")
        applied = {row[0] for row in cur.fetchall()}

    for path in files:
        version = path.name
        if version in applied:
            print(f"skip   {version}")
            continue
        print(f"apply  {version}")
        sql = path.read_text()
        with conn.cursor() as cur:
            cur.execute(sql)  # psycopg3 runs multi-statement SQL in one call
            cur.execute(
                "INSERT INTO schema_migrations (version) VALUES (%s)", (version,)
            )
        conn.commit()

    print("migrations up to date")


def seed_mock_data(conn: psycopg.Connection) -> None:
    """Insert a demo dataset. No-op when the customer table already has rows.

    Self-contained plain-SQL seeding (no app imports) so it also runs inside the
    migrate container. Mirrors the shape of app.main.seed_mock_data but smaller.
    """
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM customer")
        if cur.fetchone()[0] > 0:
            print("seed   skipped (customer table not empty)")
            return

        # Demo client -----------------------------------------------------
        cur.execute(
            "INSERT INTO client (name, minutes_saved) VALUES (%s, %s) RETURNING id",
            ("Demo Client", 0),
        )
        client_id = cur.fetchone()[0]

        # Customers -------------------------------------------------------
        customer_ids: list[int] = []
        for i in range(1, NUM_CUSTOMERS + 1):
            is_male = i % 2 == 0
            cur.execute(
                """
                INSERT INTO customer
                    (name, salutation, birthdate, flexibility, phone_number, client_id)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    random_name(is_male),
                    "Herr" if is_male else "Frau",
                    date(1970 + (i % 30), (i % 12) + 1, (i % 28) + 1),
                    round(random.random(), 2),
                    f"+4366000{i:05d}",
                    client_id,
                ),
            )
            customer_ids.append(cur.fetchone()[0])

        # Appointments: a dentist-practice calendar for every day in June —
        # dense back-to-back 30-min slots on the :00/:30 grid, a midday lunch
        # break, a short Friday and a closed weekend, mostly booked with a few
        # gaps and cancellations. Track one appointment per customer for calls.
        lunch_start = time(12, 30)
        lunch_end = time(13, 30)
        appt_by_customer: dict[int, int] = {}
        appt_count = 0
        current_day = SEED_START
        while current_day <= SEED_END:
            weekday = current_day.weekday()
            if weekday >= 5:
                # Practice closed on the weekend (Sat/Sun).
                current_day += timedelta(days=1)
                continue

            # Half-day on Friday, like many practices.
            close = time(13, 0) if weekday == 4 else time(17, 0)
            day_end = datetime.combine(current_day, close, tzinfo=TIMEZONE)
            lunch_from = datetime.combine(current_day, lunch_start, tzinfo=TIMEZONE)
            lunch_to = datetime.combine(current_day, lunch_end, tzinfo=TIMEZONE)

            # Collect every bookable 30-min slot for the day (skipping lunch).
            day_slots: list[tuple[datetime, datetime]] = []
            slot_start = datetime.combine(current_day, time(9, 0), tzinfo=TIMEZONE)
            while slot_start < day_end:
                slot_end = slot_start + timedelta(minutes=SLOT_MINUTES)
                if slot_end > day_end:
                    break
                if not (lunch_from <= slot_start < lunch_to):
                    day_slots.append((slot_start, slot_end))
                slot_start = slot_end

            # A busy practice: leave only 0-3 slots free per day, book the rest.
            free_count = min(random.randint(0, 3), len(day_slots))
            free_idx = set(random.sample(range(len(day_slots)), free_count))

            for idx, (start, end) in enumerate(day_slots):
                if idx in free_idx:
                    continue
                cancelled = random.random() < 0.06
                customer_id = random.choice(customer_ids)
                cur.execute(
                    """
                    INSERT INTO appointment
                        (start_time, end_time, earliest_possible_date,
                         cancelled, recovering, customer_id)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (start, end, current_day, cancelled, False, customer_id),
                )
                appt_id = cur.fetchone()[0]
                appt_by_customer.setdefault(customer_id, appt_id)
                appt_count += 1

            current_day += timedelta(days=1)

        # Past recovery calls so the ranking's history features have material.
        call_count = 0
        history_base = datetime(2026, 6, 1, 9, 0, tzinfo=TIMEZONE)
        for n, customer_id in enumerate(customer_ids):
            appt_id = appt_by_customer.get(customer_id)
            if appt_id is None:
                continue
            for k in range((n % 3) + 1):  # 1-3 prior calls => some fatigue
                started = history_base + timedelta(days=n % 5, hours=k)
                cur.execute(
                    """
                    INSERT INTO recovery_call
                        (result, direction, start_time, end_time,
                         transcript, summary, appointment_id, customer_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        PAST_RESULTS[(n + k) % len(PAST_RESULTS)],
                        "outgoing",
                        started,
                        started + timedelta(minutes=2),
                        None,
                        None,
                        appt_id,
                        customer_id,
                    ),
                )
                call_count += 1

    conn.commit()
    print(
        f"seed   inserted {len(customer_ids)} customers, "
        f"{appt_count} appointments and {call_count} recovery calls"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seed",
        action="store_true",
        help="insert mock data after applying migrations (skipped if data exists)",
    )
    args = parser.parse_args()

    dsn = get_dsn()
    with psycopg.connect(dsn) as conn:
        apply_migrations(conn)
        if args.seed:
            seed_mock_data(conn)


if __name__ == "__main__":
    main()
