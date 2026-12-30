"""Explicit database initialization, admin creation, and sample data CLI.

Usage:
    python -m database.init_db                 # Create schema only (non-destructive)
    python -m database.init_db --create-admin  # Prompt or read env vars to create admin
    python -m database.init_db --dev-admin     # Create dev-only sample admin account
    python -m database.init_db --seed          # Insert sample fictional dataset safely
"""

import argparse
import getpass
import os
import sys
from pathlib import Path

from werkzeug.security import generate_password_hash

# Ensure project root is importable when executed directly
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import Config
from database import connect_db, init_schema, log_audit
from database.sample_data import seed_sample_data


def create_admin(db_path: str, username: str, email: str, password: str, full_name: str = "System Administrator"):
    conn = connect_db(db_path)
    try:
        existing = conn.execute(
            "SELECT id, username FROM users WHERE lower(username) = lower(?) OR lower(email) = lower(?)",
            (username, email),
        ).fetchone()
        if existing:
            print(f"[INFO] User '{existing['username']}' already exists (id={existing['id']}). Skipping creation.")
            return existing["id"]

        pw_hash = generate_password_hash(password)
        cur = conn.execute(
            """
            INSERT INTO users (username, email, password_hash, full_name, role, is_active)
            VALUES (?, ?, ?, ?, 'admin', 1)
            """,
            (username.strip(), email.strip().lower(), pw_hash, full_name.strip()),
        )
        user_id = cur.lastrowid
        log_audit(conn, user_id, "user", user_id, "create_admin", f"Administrator account '{username}' initialized.")
        conn.commit()
        print(f"[OK] Created admin account '{username}' ({email}).")
        return user_id
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="Initialize Email Marketing Analytics SQLite database.")
    parser.add_argument("--create-admin", action="store_true", help="Create an administrator account using env vars or interactive prompt.")
    parser.add_argument("--dev-admin", action="store_true", help="Create a development-only sample admin account (username from ADMIN_USERNAME or 'admin').")
    parser.add_argument("--seed", action="store_true", help="Seed fictional sample customers, predefined segments, and simulated campaigns.")
    parser.add_argument("--force-seed", action="store_true", help="Insert sample data even if customers table is not empty.")
    args = parser.parse_args()

    db_path = Config.DATABASE_PATH
    schema_path = Config.SCHEMA_PATH

    print(f"[INIT] Ensuring schema exists at: {db_path}")
    init_schema(db_path, schema_path)
    print("[OK] Schema verified (existing data preserved).")

    admin_id = None
    if args.create_admin or args.dev_admin:
        username = os.environ.get("ADMIN_USERNAME") or "admin"
        email = os.environ.get("ADMIN_EMAIL") or "admin@example.com"
        password = os.environ.get("ADMIN_PASSWORD")

        if args.create_admin and not password:
            username = input(f"Admin username [{username}]: ").strip() or username
            email = input(f"Admin email [{email}]: ").strip() or email
            password = getpass.getpass("Admin password (min 8 chars): ")
            if len(password) < 8:
                print("[ERROR] Password must be at least 8 characters.")
                sys.exit(1)
        elif args.dev_admin and not password:
            password = "Admin@12345!"
            print("[WARN] Using development-only password for local testing. Change it for any shared deployment.")
            print(f"       Username: {username} | Email: {email} | Password: {password}")

        admin_id = create_admin(db_path, username, email, password)

    if args.seed or args.force_seed:
        result = seed_sample_data(db_path, created_by=admin_id, force=args.force_seed)
        print(f"[SEED] {result}")


if __name__ == "__main__":
    main()
