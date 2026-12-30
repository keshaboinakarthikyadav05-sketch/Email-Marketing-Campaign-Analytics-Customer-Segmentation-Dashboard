# Email Marketing Campaign Analytics & Customer Segmentation Dashboard

A complete, responsive, end-to-end **Email Marketing Analytics & Customer Segmentation** web application built with **Python, Flask, SQLite, Pandas, Chart.js, HTML5, CSS3, and Vanilla JavaScript**.

Designed as a practical portfolio project demonstrating the day-to-day responsibilities of an **Email Marketing Analyst** (ideal for **Cognizant** and similar analytics roles): customer data management, 7-rule data validation, consent-aware audience segmentation, campaign tracking, dynamic KPI analytics, privacy/compliance auditing, and downloadable CSV/Excel reporting.

---

## Business Problem & Objectives

Marketing teams frequently struggle with fragmented spreadsheets containing duplicate emails, malformed addresses, missing attributes, and unsubscribed contacts. Sending campaigns to unvalidated lists harms deliverability, distorts engagement metrics, and creates compliance risk.

**Objectives:**
- Centralize customer records in a relational SQLite database with foreign key constraints.
- Automate 7-rule data quality auditing without silently altering or discarding records.
- Enforce consent and subscription eligibility before building campaign audiences.
- Track simulated campaign performance metrics using dynamic server-side calculations.
- Deliver exportable CSV/Excel executive reports directly from live database data.

---

## Key Features

1. **Authentication & Security:** Session-based administrator login, Werkzeug password hashing, CSRF protection on state-changing API calls, parameterized SQL queries, and protected routes.
2. **Overview Dashboard:** 6 live KPI cards + 6 interactive Chart.js visualizations (city, interest, subscription split, delivery performance, campaign comparison, monthly trend).
3. **Customer Management:** Full CRUD, search, filter (city, interest, subscription status), sort, pagination, detail view, and **CSV/Excel bulk import** with preview, validation summary, and downloadable error report for rejected rows.
4. **Data Validation Module:** Detects invalid emails, duplicate emails, missing names, missing emails, missing interests, invalid ages, and inconsistent subscription statuses—never modifies records automatically.
5. **Audience Segmentation:** 6 predefined segments + custom multi-condition (AND/OR) segment builder with live match counts, consent-eligibility filtering, and CSV export.
6. **Campaign Management:** Create, edit, filter, and delete Draft campaigns; links to saved segments; warns when ineligible customers are excluded; clearly labels simulated data.
7. **Campaign Analytics:** Dynamic calculation of Delivery Rate, Bounce Rate, Open Rate, Click-Through Rate (CTR), and Conversion Rate with zero-denominator safety, 2-decimal precision, and metric consistency checks.
8. **Privacy & Compliance:** Tracks consent status, consent/unsubscribe dates, marketing eligibility, and system audit logs with an explicit non-certification disclaimer.
9. **Reporting Center:** Download 5 report types in **CSV** or **Excel (.xlsx)** format with title, generation date, record counts, and summary metadata.

---

## Technology Stack

- **Frontend:** HTML5, CSS3, Vanilla JavaScript, Chart.js 4
- **Backend:** Python 3, Flask (REST API architecture)
- **Database:** SQLite3 with relational schema & foreign keys
- **Data Processing:** Pandas, OpenPyXL, Regex email validation
- **Testing:** Pytest

---

## Project Folder Structure

```text
email-marketing-analytics/
|-- app.py
|-- config.py
|-- database.py
|-- requirements.txt
|-- README.md
|-- .gitignore
|-- .env.example
|-- backend/
|   |-- __init__.py
|   |-- auth.py
|   |-- customers.py
|   |-- validation.py
|   |-- segmentation.py
|   |-- campaigns.py
|   |-- analytics.py
|   |-- reports.py
|   |-- compliance.py
|-- database/
|   |-- __init__.py
|   |-- schema.sql
|   |-- init_db.py
|   |-- sample_data.py
|-- frontend/
|   |-- index.html
|   |-- login.html
|   |-- css/
|   |   |-- style.css
|   |-- js/
|       |-- app.js
|       |-- dashboard.js
|       |-- customers.js
|       |-- validation.js
|       |-- segmentation.js
|       |-- campaigns.js
|       |-- analytics.js
|       |-- reports.js
|       |-- compliance.js
|-- uploads/
|-- exports/
|-- tests/
    |-- __init__.py
    |-- conftest.py
    |-- test_app.py
```

---

## Database Schema

7 normalized SQLite tables in `database/schema.sql`:

1. `users` — Admin/analyst accounts with hashed passwords.
2. `customers` — Customer profiles (`full_name`, `email`, `age`, `gender`, `city`, `interest`, `subscription_status`, `activity_status`, `date_added`).
3. `customer_consent` — Consent status (`Granted`/`Revoked`/`Pending`), `consent_date`, `unsubscribe_date`, `consent_source` (FK → `customers.id`).
4. `segments` — Predefined and custom segment definitions stored as JSON rules.
5. `campaigns` — Campaign metadata, status (`Draft`/`Scheduled`/`Completed`/`Cancelled`), target audience, and simulated flag.
6. `campaign_metrics` — Delivery/engagement counts with SQL `CHECK` constraints enforcing `delivered + bounced <= sent`, `opened <= delivered`, `clicked <= delivered`, and `conversions <= clicked`.
7. `audit_logs` — Immutable history of authentication, customer, import, campaign, and consent actions.

---

## Installation & Setup

```bash
cd email-marketing-analytics

# 1. Create virtual environment
python -m venv .venv

# 2. Activate virtual environment
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Optional: copy .env.example to .env and set a strong SECRET_KEY
cp .env.example .env
```

---

## Initialize Database, Admin Account & Sample Data

```bash
# Option A: Development quick-start (creates schema, dev admin & 115 fictional customers + 6 simulated campaigns)
python -m database.init_db --dev-admin --seed

# Option B: Interactive / environment-based admin creation
python -m database.init_db --create-admin --seed
```

> **Note:** Running `app.py` never drops or erases existing database data. Re-running `--seed` skips duplicating customer records when data is already present.

---

## Running the Application

```bash
python app.py
```

Open your browser to: **http://127.0.0.1:5000**

---

## User Workflows

- **Upload Customer Data:** Go to *Customer Management → Import CSV / Excel*. Required columns: `full_name, email, city, interest, subscription_status`. Review the validation preview, download the rejected-rows CSV if needed, then click *Import Valid Records*.
- **Create Segments:** Go to *Audience Segmentation → + Custom Segment*, combine rules with `AND`/`OR`, preview eligible vs. excluded counts, save, or export CSV.
- **Create Campaigns:** Go to *Campaign Management → + Create Campaign*, select a saved segment (ineligible contacts are automatically excluded with a compliance warning), and enter optional simulated metrics.
- **Analyze Performance:** Go to *Campaign Analytics*, filter by individual campaign or view combined totals, and inspect calculated rates rounded to 2 decimal places.
- **Export Reports:** Go to *Reports* and download any of the 5 reports as CSV or Excel.

---

## Testing

```bash
pytest -v
```

Tests cover authentication, unauthorized access, CSRF enforcement, customer CRUD, all 7 data-validation rules, CSV import preview/commit & edge cases (empty file, wrong extension, missing columns), segmentation & consent eligibility, campaign metric math & edge cases (zero denominators, inconsistent metrics), and CSV report generation.

---

## Screenshots (Placeholders)

- `docs/screenshots/dashboard.png` — *Dashboard Overview*
- `docs/screenshots/customers.png` — *Customer Management & Import Preview*
- `docs/screenshots/validation.png` — *Data Validation Audit*
- `docs/screenshots/segmentation.png` — *Audience Segmentation Builder*
- `docs/screenshots/analytics.png` — *Campaign Performance Analytics*

---

## Limitations & Future Improvements

- **Simulated Campaign Data:** Live SMTP / SendGrid / Amazon SES email dispatch is not connected in this version.
- **Privacy Notice:** The Privacy & Compliance module helps track consent and audit logs; it does **not** certify legal compliance with GDPR, CAN-SPAM, DPDP, or other laws.
- **Future Enhancements:** Real ESP integration with webhook bounce/open tracking, scheduled sends via APScheduler/Celery, A/B subject-line testing, and PostgreSQL deployment option.
