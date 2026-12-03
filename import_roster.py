"""Import a validated CSV into the private Neon event roster."""

import argparse
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

from app import ROOT, load_roster


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roster", type=Path)
    args = parser.parse_args()
    roster = load_roster(args.roster)
    load_dotenv(ROOT / ".env.local")
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        parser.error("Set DATABASE_URL before importing a roster")
    try:
        with psycopg.connect(database_url, connect_timeout=10, prepare_threshold=None) as db:
            db.execute("CREATE SCHEMA IF NOT EXISTS talabat_event")
            db.execute("""
                CREATE TABLE IF NOT EXISTS talabat_event.roster (
                    employee_id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
                    color INTEGER NOT NULL, kind TEXT NOT NULL
                )
            """)
            with db.cursor() as cursor:
                cursor.executemany("""
                    INSERT INTO talabat_event.roster (employee_id, name, role, color, kind)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (employee_id) DO UPDATE
                    SET name = EXCLUDED.name, role = EXCLUDED.role,
                        color = EXCLUDED.color, kind = EXCLUDED.kind
                """, [(identifier, *person) for identifier, person in roster.items()])
    except psycopg.Error as error:
        parser.exit(1, f"Roster import failed ({type(error).__name__}, SQLSTATE={error.sqlstate}).\n")
    print(f"Imported {len(roster)} roster entries into Neon.")


if __name__ == "__main__":
    main()
