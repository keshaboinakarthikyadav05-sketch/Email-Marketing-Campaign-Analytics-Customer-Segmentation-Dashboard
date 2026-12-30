"""Fictional sample dataset generator for local development and demo purposes.

Contains ZERO real personal information. Intentionally includes a small number of
realistic data-quality defects (duplicates, invalid emails, missing values,
invalid ages, inconsistent subscription statuses) so the Data Validation module
can demonstrate real-world cleansing workflows.
"""

import json
import random
from datetime import date, timedelta

from database import connect_db, log_audit

PREDEFINED_SEGMENTS = [
    {
        "name": "Technology Interested Customers",
        "description": "All customers interested in Technology.",
        "conditions": {"logic": "AND", "rules": [{"field": "interest", "operator": "equals", "value": "Technology"}]},
    },
    {
        "name": "Education Interested Customers",
        "description": "All customers interested in Education.",
        "conditions": {"logic": "AND", "rules": [{"field": "interest", "operator": "equals", "value": "Education"}]},
    },
    {
        "name": "Fashion Interested Customers",
        "description": "All customers interested in Fashion.",
        "conditions": {"logic": "AND", "rules": [{"field": "interest", "operator": "equals", "value": "Fashion"}]},
    },
    {
        "name": "Hyderabad Customers",
        "description": "All customers located in Hyderabad.",
        "conditions": {"logic": "AND", "rules": [{"field": "city", "operator": "equals", "value": "Hyderabad"}]},
    },
    {
        "name": "Active Subscribers",
        "description": "Customers with Subscribed status and Active engagement.",
        "conditions": {
            "logic": "AND",
            "rules": [
                {"field": "subscription_status", "operator": "equals", "value": "Subscribed"},
                {"field": "activity_status", "operator": "equals", "value": "Active"},
            ],
        },
    },
    {
        "name": "Inactive Subscribers",
        "description": "Customers with Subscribed status and Inactive engagement.",
        "conditions": {
            "logic": "AND",
            "rules": [
                {"field": "subscription_status", "operator": "equals", "value": "Subscribed"},
                {"field": "activity_status", "operator": "equals", "value": "Inactive"},
            ],
        },
    },
]

FIRST_NAMES = [
    "Aarav", "Ananya", "Arjun", "Bhavna", "Chaitanya", "Deepika", "Dev", "Divya",
    "Gaurav", "Harini", "Ishaan", "Jaya", "Karthik", "Kavya", "Lakshmi", "Manish",
    "Meera", "Nikhil", "Nisha", "Pranav", "Priya", "Rahul", "Rhea", "Rohan",
    "Sai", "Sakshi", "Sanjay", "Shreya", "Siddharth", "Sneha", "Suresh", "Tanvi",
    "Tarun", "Uma", "Varun", "Vidya", "Vikram", "Yash", "Zoya", "Aditya",
]

LAST_NAMES = [
    "Reddy", "Sharma", "Nair", "Patel", "Verma", "Rao", "Iyer", "Gupta",
    "Kulkarni", "Menon", "Joshi", "Kapoor", "Desai", "Bhat", "Mehta", "Kumar",
    "Singh", "Choudhary", "Mishra", "Pillai",
]

CITIES = ["Hyderabad", "Bengaluru", "Mumbai", "Chennai", "Pune", "Delhi", "Kolkata", "Ahmedabad"]
INTERESTS = ["Technology", "Education", "Fashion", "Finance", "Healthcare", "Travel", "Sports"]
GENDERS = ["Female", "Male", "Non-binary", "Prefer not to say"]
DOMAINS = ["example.com", "demo-mail.org", "samplemail.net", "fictional.test"]


def _ensure_predefined_segments(conn, created_by: int | None):
    for seg in PREDEFINED_SEGMENTS:
        conn.execute(
            """
            INSERT OR IGNORE INTO segments (name, description, conditions_json, is_predefined, created_by)
            VALUES (?, ?, ?, 1, ?)
            """,
            (seg["name"], seg["description"], json.dumps(seg["conditions"]), created_by),
        )


def seed_sample_data(db_path: str, created_by: int | None = None, force: bool = False) -> str:
    """Seed 115 fictional customers (with intentional DQ issues), 6 predefined segments, and 6 simulated campaigns."""
    conn = connect_db(db_path)
    try:
        _ensure_predefined_segments(conn, created_by)

        customer_count = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        if customer_count > 0 and not force:
            conn.commit()
            return f"Database already contains {customer_count} customers. Predefined segments verified; skipped duplicate customer seeding."

        rng = random.Random(42)
        today = date(2026, 12, 15)

        customers_to_insert = []
        valid_emails = []

        # 1. Generate 100 clean base customers
        for i in range(1, 101):
            first = FIRST_NAMES[(i * 3) % len(FIRST_NAMES)]
            last = LAST_NAMES[(i * 7) % len(LAST_NAMES)]
            full_name = f"{first} {last}"
            email = f"{first.lower()}.{last.lower()}{i}@{DOMAINS[i % len(DOMAINS)]}"
            age = rng.randint(19, 62)
            gender = rng.choice(GENDERS)
            # Weight Hyderabad slightly higher for realistic regional clustering
            city = rng.choices(CITIES, weights=[28, 18, 14, 12, 10, 8, 5, 5], k=1)[0]
            interest = rng.choices(INTERESTS, weights=[26, 20, 18, 10, 10, 9, 7], k=1)[0]
            sub_status = rng.choices(["Subscribed", "Unsubscribed"], weights=[78, 22], k=1)[0]
            activity_status = rng.choices(["Active", "Inactive", "New"], weights=[60, 28, 12], k=1)[0]
            days_ago = rng.randint(5, 240)
            date_added = (today - timedelta(days=days_ago)).isoformat()

            if sub_status == "Subscribed":
                # A few subscribed records intentionally lack explicit consent for privacy module demo
                if i in (15, 42, 77):
                    consent_status = "Pending"
                    consent_date = None
                    unsubscribe_date = None
                    consent_source = "Legacy Import (Unconfirmed)"
                else:
                    consent_status = "Granted"
                    consent_date = date_added
                    unsubscribe_date = None
                    consent_source = rng.choice(["Website Signup", "Newsletter Form", "Event Registration"])
            else:
                consent_status = "Revoked"
                consent_date = (today - timedelta(days=days_ago + 20)).isoformat()
                unsubscribe_date = (today - timedelta(days=max(1, days_ago - 10))).isoformat()
                consent_source = "Unsubscribe Link"

            valid_emails.append(email)
            customers_to_insert.append(
                (full_name, email, age, gender, city, interest, sub_status, activity_status, date_added,
                 consent_status, consent_date, unsubscribe_date, consent_source)
            )

        # 2. Add 15 realistic data-quality defect rows (total 115 fictional customers)
        defect_rows = [
            # Duplicate emails (4)
            ("Aarav Dup One", valid_emails[0], 29, "Male", "Hyderabad", "Technology", "Subscribed", "Active", "2026-10-05", "Granted", "2026-10-05", None, "CSV Import"),
            ("Priya Dup Two", valid_emails[1], 31, "Female", "Bengaluru", "Education", "Subscribed", "Active", "2026-10-12", "Granted", "2026-10-12", None, "CSV Import"),
            ("Rohan Dup Three", valid_emails[2], 25, "Male", "Mumbai", "Fashion", "Subscribed", "Inactive", "2026-11-02", "Granted", "2026-11-02", None, "CSV Import"),
            ("Kavya Dup Four", valid_emails[3], 34, "Female", "Hyderabad", "Technology", "Unsubscribed", "Inactive", "2026-11-10", "Revoked", "2026-08-01", "2026-11-10", "Unsubscribe Link"),
            # Invalid email formats (4)
            ("Invalid Mail One", "invalid-email-format", 27, "Male", "Hyderabad", "Technology", "Subscribed", "Active", "2026-09-14", "Granted", "2026-09-14", None, "Website Signup"),
            ("Invalid Mail Two", "user@nodomain", 30, "Female", "Chennai", "Education", "Subscribed", "Active", "2026-09-20", "Granted", "2026-09-20", None, "Event Registration"),
            ("Invalid Mail Three", "@missinguser.example.com", 36, "Male", "Pune", "Fashion", "Subscribed", "Inactive", "2026-10-01", "Granted", "2026-10-01", None, "Website Signup"),
            ("Invalid Mail Four", "double..dot@example.com", 24, "Female", "Delhi", "Technology", "Subscribed", "New", "2026-10-18", "Pending", None, None, "Legacy Import"),
            # Missing names (2)
            ("", "missingname1@example.com", 28, "Female", "Hyderabad", "Education", "Subscribed", "Active", "2026-10-22", "Granted", "2026-10-22", None, "Newsletter Form"),
            (None, "missingname2@example.com", 41, "Male", "Mumbai", "Finance", "Subscribed", "Active", "2026-10-25", "Granted", "2026-10-25", None, "Newsletter Form"),
            # Missing email addresses (2)
            ("No Email Person", "", 33, "Male", "Bengaluru", "Healthcare", "Subscribed", "Active", "2026-11-05", "Pending", None, None, "Manual Entry"),
            ("Blank Email User", None, 26, "Female", "Hyderabad", "Fashion", "Unsubscribed", "Inactive", "2026-11-06", "Revoked", "2026-06-10", "2026-11-06", "Manual Entry"),
            # Missing interest (1)
            ("No Interest User", "nointerest.user@example.com", 35, "Female", "Chennai", "", "Subscribed", "Active", "2026-11-12", "Granted", "2026-11-12", None, "Website Signup"),
            # Invalid age values (1)
            ("Invalid Age User", "invalidage.user@example.com", 150, "Male", "Pune", "Technology", "Subscribed", "Active", "2026-11-18", "Granted", "2026-11-18", None, "CSV Import"),
            # Inconsistent subscription status (1)
            ("Weird Status User", "weirdstatus.user@example.com", 29, "Non-binary", "Delhi", "Education", "Maybe Later", "Active", "2026-11-22", "Pending", None, None, "CSV Import"),
        ]
        customers_to_insert.extend(defect_rows)

        for row in customers_to_insert:
            (full_name, email, age, gender, city, interest, sub_status, activity_status, date_added,
             consent_status, consent_date, unsubscribe_date, consent_source) = row
            cur = conn.execute(
                """
                INSERT INTO customers
                    (full_name, email, age, gender, city, interest, subscription_status, activity_status, date_added)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (full_name, email, age, gender, city, interest, sub_status, activity_status, date_added),
            )
            cid = cur.lastrowid
            conn.execute(
                """
                INSERT INTO customer_consent
                    (customer_id, consent_status, consent_date, unsubscribe_date, consent_source)
                VALUES (?, ?, ?, ?, ?)
                """,
                (cid, consent_status, consent_date, unsubscribe_date, consent_source),
            )

        # 3. Seed 6 simulated marketing campaigns across different months
        seg_map = {
            r["name"]: r["id"]
            for r in conn.execute("SELECT id, name FROM segments").fetchall()
        }

        sample_campaigns = [
            {
                "name": "Q2 Tech Digest Newsletter [Simulated]",
                "description": "Monthly roundup of cloud, AI, and analytics tutorials for technology enthusiasts.",
                "segment_name": "Technology Interested Customers",
                "status": "Completed",
                "metric_date": "2026-07-15",
                "sent": 1200, "delivered": 1140, "bounced": 60, "opened": 502, "clicked": 182, "conversions": 41,
            },
            {
                "name": "Hyderabad Career Upskill Drive [Simulated]",
                "description": "Regional webinar invitation for analytics and engineering learners in Hyderabad.",
                "segment_name": "Hyderabad Customers",
                "status": "Completed",
                "metric_date": "2026-08-20",
                "sent": 980, "delivered": 941, "bounced": 39, "opened": 442, "clicked": 169, "conversions": 52,
            },
            {
                "name": "Back-to-Campus EdTech Offers [Simulated]",
                "description": "Curated online certification discounts targeting Education interested subscribers.",
                "segment_name": "Education Interested Customers",
                "status": "Completed",
                "metric_date": "2026-09-10",
                "sent": 850, "delivered": 808, "bounced": 42, "opened": 347, "clicked": 119, "conversions": 29,
            },
            {
                "name": "Festive Fashion Preview [Simulated]",
                "description": "Early-access seasonal catalog showcase for Fashion segment subscribers.",
                "segment_name": "Fashion Interested Customers",
                "status": "Completed",
                "metric_date": "2026-10-18",
                "sent": 1450, "delivered": 1363, "bounced": 87, "opened": 613, "clicked": 245, "conversions": 68,
            },
            {
                "name": "Year-End Active Member Appreciation [Simulated]",
                "description": "Exclusive loyalty perk campaign for active opted-in subscribers.",
                "segment_name": "Active Subscribers",
                "status": "Completed",
                "metric_date": "2026-11-28",
                "sent": 1800, "delivered": 1728, "bounced": 72, "opened": 881, "clicked": 363, "conversions": 109,
            },
            {
                "name": "Winter Re-engagement Series [Simulated]",
                "description": "Planned draft campaign to re-engage inactive opted-in subscribers.",
                "segment_name": "Inactive Subscribers",
                "status": "Draft",
                "metric_date": "2026-12-20",
                "sent": 0, "delivered": 0, "bounced": 0, "opened": 0, "clicked": 0, "conversions": 0,
            },
        ]

        for c in sample_campaigns:
            seg_id = seg_map.get(c["segment_name"])
            cur = conn.execute(
                """
                INSERT INTO campaigns
                    (name, description, segment_id, target_audience, status, total_recipients, is_simulated, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    c["name"],
                    c["description"],
                    seg_id,
                    c["segment_name"],
                    c["status"],
                    c["sent"],
                    created_by,
                    f"{c['metric_date']} 10:00:00",
                ),
            )
            camp_id = cur.lastrowid
            conn.execute(
                """
                INSERT INTO campaign_metrics
                    (campaign_id, sent, delivered, bounced, opened, clicked, conversions, is_simulated, metric_date)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    camp_id,
                    c["sent"],
                    c["delivered"],
                    c["bounced"],
                    c["opened"],
                    c["clicked"],
                    c["conversions"],
                    c["metric_date"],
                ),
            )

        log_audit(
            conn,
            created_by,
            "system",
            None,
            "seed_sample_data",
            f"Seeded {len(customers_to_insert)} fictional customers, {len(PREDEFINED_SEGMENTS)} predefined segments, and {len(sample_campaigns)} simulated campaigns.",
        )
        conn.commit()
        return f"Seeded {len(customers_to_insert)} fictional customers, {len(PREDEFINED_SEGMENTS)} predefined segments, and {len(sample_campaigns)} simulated campaigns."
    finally:
        conn.close()
