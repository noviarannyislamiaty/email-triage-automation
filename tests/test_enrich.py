from triage.enrich import bucket, extract_entities, priority_score, route

BODY = ("Regarding invoice INV-2026-1234 for $12,500.50 which is now overdue. Ticket TCK-55555. "
        "Payment due 2026-12-09. Call +1-555-123-4567 or visit https://portal.acme.example/x")


def _email(cat="billing", body=BODY, subject="Overdue invoice", domain="foo.example"):
    return {"subject": subject, "body": body, "predicted_category": cat, "confidence": 0.9,
            "from_email": f"a@{domain}", "from_name": "Ada Lovell", "received_at": "2026-12-08T09:00"}


def test_entity_extraction():
    ent = extract_entities(_email())
    assert ent["invoice_ids"] == ["INV-2026-1234"]
    assert ent["ticket_ids"] == ["TCK-55555"]
    assert ent["max_amount"] == 12500.50
    assert ent["earliest_date"] == "2026-12-09"
    assert ent["phones"] == ["+1-555-123-4567"]
    assert ent["urls"] == ["https://portal.acme.example/x"]


def test_job_role_extraction():
    e = _email("job_application", "I would like to apply for the Motion Designer position.", "Application: Motion Designer")
    assert extract_entities(e)["role"] == "Motion Designer"


def test_priority_ordering_and_spam(spec):
    p = next(n for n in spec["nodes"] if n["id"] == "priority")["params"]
    urgent = _email()
    urgent["entities"] = extract_entities(urgent)
    calm = _email("job_application", "Hi, I would like to apply. No hurry at all.", "Application")
    calm["entities"] = extract_entities(calm)
    spam = _email("spam", "URGENT win today ASAP $50,000", "URGENT")
    spam["entities"] = extract_entities(spam)
    s_urgent, reasons = priority_score(urgent, p)
    assert s_urgent > priority_score(calm, p)[0]
    assert any("overdue" in r for r in reasons) and any("deadline" in r for r in reasons)
    assert priority_score(spam, p)[0] == 0
    assert bucket(95, p["thresholds"]) == "P1" and bucket(0, p["thresholds"]) == "P4"


def test_vip_domain_boost(spec):
    p = next(n for n in spec["nodes"] if n["id"] == "priority")["params"]
    a, b = _email(domain="foo.example"), _email(domain=p["vip_domains"][0])
    for e in (a, b):
        e["entities"] = extract_entities(e)
    assert priority_score(b, p)[0] - priority_score(a, p)[0] in (p["vip_points"], 100 - priority_score(a, p)[0])


def test_low_confidence_goes_to_human_review(spec):
    p = next(n for n in spec["nodes"] if n["id"] == "route")["params"]
    e = _email()
    e["priority"] = "P1"
    assert route(e, p)["queue"] == "finance"
    assert "#inbox-escalations" in route(e, p)["notify"]
    e["confidence"] = 0.2
    r = route(e, p)
    assert r["queue"] == "human-review" and r["needs_review"] is True
