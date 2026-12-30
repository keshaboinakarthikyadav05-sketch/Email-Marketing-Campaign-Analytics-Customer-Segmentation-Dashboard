import io

from backend.analytics import compute_campaign_rates, safe_rate
from backend.campaigns import validate_campaign_metrics
from backend.validation import is_valid_email
from database import connect_db


# ---------------- Authentication & Authorization ----------------

def test_unauthorized_access_blocked(client):
    assert client.get("/api/customers").status_code == 401
    assert client.get("/api/analytics/dashboard").status_code == 401
    assert client.get("/api/validation/run").status_code == 401
    assert client.get("/api/segments").status_code == 401
    assert client.get("/api/campaigns").status_code == 401
    assert client.get("/api/reports/catalog").status_code == 401
    assert client.get("/api/compliance/customers").status_code == 401


def test_login_logout_flow(client):
    bad = client.post("/api/auth/login", json={"username": "testadmin", "password": "wrong"})
    assert bad.status_code == 401

    good = client.post("/api/auth/login", json={"username": "testadmin", "password": "TestPass123!"})
    assert good.status_code == 200
    data = good.get_json()
    assert "csrf_token" in data
    assert data["user"]["username"] == "testadmin"

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.get_json()["authenticated"] is True

    out = client.post("/api/auth/logout")
    assert out.status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_csrf_required_on_mutations(client, auth_headers):
    # Without CSRF token header -> 403
    res = client.post("/api/customers", json={
        "full_name": "No CSRF", "email": "nocsrf@example.com", "city": "Hyderabad", "interest": "Tech",
    })
    assert res.status_code == 403


# ---------------- Customer CRUD ----------------

def test_customer_crud_lifecycle(client, auth_headers):
    # Create
    res = client.post("/api/customers", headers=auth_headers, json={
        "full_name": "Aarav Tester",
        "email": "aarav.tester@example.com",
        "age": 27,
        "gender": "Male",
        "city": "Hyderabad",
        "interest": "Technology",
        "subscription_status": "Subscribed",
    })
    assert res.status_code == 201
    cid = res.get_json()["id"]

    # Duplicate email rejected on direct create
    dup = client.post("/api/customers", headers=auth_headers, json={
        "full_name": "Duplicate Tester",
        "email": "aarav.tester@example.com",
        "city": "Hyderabad",
        "interest": "Technology",
    })
    assert dup.status_code == 409

    # Read / search
    lst = client.get("/api/customers?search=aarav.tester", headers=auth_headers)
    assert lst.status_code == 200
    assert lst.get_json()["pagination"]["total"] == 1

    # Edit
    upd = client.put(f"/api/customers/{cid}", headers=auth_headers, json={
        "full_name": "Aarav Updated",
        "city": "Bengaluru",
        "subscription_status": "Unsubscribed",
    })
    assert upd.status_code == 200

    detail = client.get(f"/api/customers/{cid}", headers=auth_headers).get_json()
    assert detail["full_name"] == "Aarav Updated"
    assert detail["city"] == "Bengaluru"
    assert detail["subscription_status"] == "Unsubscribed"
    assert detail["marketing_eligible"] is False

    # Delete
    dele = client.delete(f"/api/customers/{cid}", headers=auth_headers)
    assert dele.status_code == 200
    assert client.get(f"/api/customers/{cid}", headers=auth_headers).status_code == 404


# ---------------- Data Validation ----------------

def test_email_regex_validation():
    assert is_valid_email("user.name+1@example.com") is True
    assert is_valid_email("invalid-email") is False
    assert is_valid_email("user@nodomain") is False
    assert is_valid_email("double..dot@example.com") is False
    assert is_valid_email("") is False
    assert is_valid_email(None) is False


def test_validation_detects_all_issue_types(app_ctx, client, auth_headers):
    conn = connect_db(app_ctx.config["DATABASE_PATH"])
    rows = [
        ("Clean User", "clean@example.com", 28, "Hyderabad", "Technology", "Subscribed"),
        ("Dup User", "clean@example.com", 30, "Hyderabad", "Technology", "Subscribed"),
        ("Bad Mail", "not-an-email", 25, "Chennai", "Education", "Subscribed"),
        ("", "noname@example.com", 29, "Pune", "Fashion", "Subscribed"),
        ("No Mail", "", 31, "Mumbai", "Finance", "Subscribed"),
        ("No Interest", "noint@example.com", 26, "Delhi", "", "Subscribed"),
        ("Bad Age", "badage@example.com", 190, "Kolkata", "Sports", "Subscribed"),
        ("Bad Status", "badstat@example.com", 32, "Hyderabad", "Travel", "UnknownStatus"),
    ]
    for r in rows:
        cur = conn.execute(
            "INSERT INTO customers (full_name, email, age, city, interest, subscription_status) VALUES (?, ?, ?, ?, ?, ?)",
            r,
        )
        conn.execute(
            "INSERT INTO customer_consent (customer_id, consent_status, consent_date) VALUES (?, 'Granted', '2026-10-01')",
            (cur.lastrowid,),
        )
    conn.commit()
    conn.close()

    res = client.get("/api/validation/run", headers=auth_headers)
    assert res.status_code == 200
    data = res.get_json()
    by_type = data["summary"]["by_issue_type"]

    assert by_type.get("Duplicate Email", 0) == 2
    assert by_type.get("Invalid Email Format", 0) == 1
    assert by_type.get("Missing Name", 0) == 1
    assert by_type.get("Missing Email", 0) == 1
    assert by_type.get("Missing Interest", 0) == 1
    assert by_type.get("Invalid Age", 0) == 1
    assert by_type.get("Inconsistent Subscription Status", 0) == 1


# ---------------- CSV Import & Edge Cases ----------------

def test_csv_import_preview_and_commit(client, auth_headers):
    csv_content = (
        "full_name,email,age,city,interest,subscription_status\n"
        "Valid One,valid1@example.com,26,Hyderabad,Technology,Subscribed\n"
        "Valid Two,valid2@example.com,31,Bengaluru,Education,Subscribed\n"
        "Dup Row,valid1@example.com,26,Hyderabad,Technology,Subscribed\n"
        "Bad Email,bademail,29,Mumbai,Fashion,Subscribed\n"
        ",missingname@example.com,30,Pune,Technology,Subscribed\n"
    )
    data = {"file": (io.BytesIO(csv_content.encode("utf-8")), "customers.csv")}
    prev = client.post("/api/customers/import/preview", headers=auth_headers, data=data, content_type="multipart/form-data")
    assert prev.status_code == 200
    pdata = prev.get_json()
    assert pdata["summary"]["total_rows"] == 5
    assert pdata["summary"]["valid_records"] == 2
    assert pdata["summary"]["invalid_records"] == 3
    assert pdata["summary"]["duplicate_records"] == 1
    assert pdata["summary"]["invalid_email_records"] == 1
    assert pdata["summary"]["missing_data_records"] == 1
    assert pdata["error_report_available"] is True

    # Commit valid records only
    commit = client.post("/api/customers/import/commit", headers=auth_headers, json={"preview_token": pdata["preview_token"]})
    assert commit.status_code == 200
    assert commit.get_json()["summary"]["imported_records"] == 2


def test_csv_import_edge_cases(client, auth_headers):
    # Empty file
    res_empty = client.post(
        "/api/customers/import/preview",
        headers=auth_headers,
        data={"file": (io.BytesIO(b""), "empty.csv")},
        content_type="multipart/form-data",
    )
    assert res_empty.status_code == 400

    # Unsupported extension
    res_bad_ext = client.post(
        "/api/customers/import/preview",
        headers=auth_headers,
        data={"file": (io.BytesIO(b"hello"), "notes.txt")},
        content_type="multipart/form-data",
    )
    assert res_bad_ext.status_code == 400

    # Missing required columns
    res_bad_cols = client.post(
        "/api/customers/import/preview",
        headers=auth_headers,
        data={"file": (io.BytesIO(b"col_a,col_b\n1,2\n"), "wrongcols.csv")},
        content_type="multipart/form-data",
    )
    assert res_bad_cols.status_code == 400


# ---------------- Segmentation & Eligibility ----------------

def test_segmentation_and_eligibility(client, auth_headers):
    # Add 1 eligible, 1 unsubscribed, 1 missing consent
    r1 = client.post("/api/customers", headers=auth_headers, json={
        "full_name": "Hyd Tech Eligible", "email": "ht1@example.com", "age": 28,
        "city": "Hyderabad", "interest": "Technology", "subscription_status": "Subscribed",
    })
    assert r1.status_code == 201
    r2 = client.post("/api/customers", headers=auth_headers, json={
        "full_name": "Hyd Tech Unsub", "email": "ht2@example.com", "age": 29,
        "city": "Hyderabad", "interest": "Technology", "subscription_status": "Unsubscribed",
    })
    assert r2.status_code == 201
    r3 = client.post("/api/customers", headers=auth_headers, json={
        "full_name": "Hyd Tech Pending", "email": "ht3@example.com", "age": 30,
        "city": "Hyderabad", "interest": "Technology", "subscription_status": "Subscribed",
        "consent_status": "Pending",
    })
    assert r3.status_code == 201

    # Create custom segment
    seg = client.post("/api/segments", headers=auth_headers, json={
        "name": "Hyd Tech Test",
        "conditions": {
            "logic": "AND",
            "rules": [
                {"field": "city", "operator": "equals", "value": "Hyderabad"},
                {"field": "interest", "operator": "equals", "value": "Technology"},
            ],
        },
    })
    assert seg.status_code == 201
    seg_id = seg.get_json()["id"]

    detail = client.get(f"/api/segments/{seg_id}?eligible_only=true", headers=auth_headers).get_json()
    assert detail["total_matched"] == 3
    assert detail["eligible_count"] == 1
    assert detail["ineligible_count"] == 2
    assert len(detail["members"]) == 1
    assert detail["members"][0]["email"] == "ht1@example.com"


# ---------------- Campaigns, Analytics & Edge Cases ----------------

def test_campaign_metrics_calculations_and_edge_cases():
    assert safe_rate(0, 0) == 0.0
    assert safe_rate(50, 0) == 0.0
    assert safe_rate(95, 100) == 95.0

    # Zero delivered & zero clicked
    zero = compute_campaign_rates({"sent": 0, "delivered": 0, "bounced": 0, "opened": 0, "clicked": 0, "conversions": 0})
    assert zero["delivery_rate"] == 0.0
    assert zero["open_rate"] == 0.0
    assert zero["click_through_rate"] == 0.0
    assert zero["bounce_rate"] == 0.0
    assert zero["conversion_rate"] == 0.0

    # Standard math check
    rates = compute_campaign_rates({"sent": 1000, "delivered": 950, "bounced": 50, "opened": 475, "clicked": 190, "conversions": 38})
    assert rates["delivery_rate"] == 95.00
    assert rates["bounce_rate"] == 5.00
    assert rates["open_rate"] == 50.00
    assert rates["click_through_rate"] == 20.00
    assert rates["conversion_rate"] == 20.00

    # Invalid metric consistency checks
    assert validate_campaign_metrics(100, 90, 20, 0, 0, 0)  # delivered + bounced > sent
    assert validate_campaign_metrics(100, 80, 10, 85, 0, 0)  # opened > delivered
    assert validate_campaign_metrics(100, 80, 10, 50, 85, 0)  # clicked > delivered
    assert validate_campaign_metrics(100, 80, 10, 50, 20, 25)  # conversions > clicked


def test_campaign_creation_and_reports(client, auth_headers):
    camp = client.post("/api/campaigns", headers=auth_headers, json={
        "name": "Test Launch [Simulated]",
        "description": "Unit test campaign",
        "status": "Draft",
        "sent": 500, "delivered": 480, "bounced": 20,
        "opened": 240, "clicked": 96, "conversions": 24,
    })
    assert camp.status_code == 201
    camp_id = camp.get_json()["id"]

    # Invalid metrics rejected via API
    bad_camp = client.post("/api/campaigns", headers=auth_headers, json={
        "name": "Bad Metrics", "sent": 100, "delivered": 90, "bounced": 30,
    })
    assert bad_camp.status_code == 400

    # Dashboard on empty customers works safely
    dash = client.get("/api/analytics/dashboard", headers=auth_headers)
    assert dash.status_code == 200
    assert dash.get_json()["kpis"]["total_campaigns"] == 1

    # Download all 5 reports as CSV
    for key in ("customers", "validation", "segmentation", "campaigns", "privacy"):
        rep = client.get(f"/api/reports/download/{key}?format=csv", headers=auth_headers)
        assert rep.status_code == 200
        assert b"Report Title" in rep.data

    # Delete draft campaign
    assert client.delete(f"/api/campaigns/{camp_id}", headers=auth_headers).status_code == 200
