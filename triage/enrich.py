"""Entity extraction, priority scoring and routing rules (pure functions)."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_RE = re.compile(r"\+?\d{1,2}-\d{3}-\d{3}-\d{4}")
MONEY_RE = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})*(?:\.\d{2})?|\d+(?:\.\d{2})?)")
INVOICE_RE = re.compile(r"\bINV-\d{4}-\d{4}\b")
TICKET_RE = re.compile(r"\bTCK-\d{5}\b")
DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
URL_RE = re.compile(r"https?://[^\s)]+")
ROLE_RE = re.compile(r"(?:apply for the|position|for the) ([A-Z][a-z]+(?: [A-Z][a-z]+)*?) (?:position|role)")
ROLE_SUBJ_RE = re.compile(r"(?:Application: |Applying for the )([A-Z][\w ]+?)(?: role|$)")


def extract_entities(email: dict[str, Any]) -> dict[str, Any]:
    """Pull structured fields out of subject + body with regular expressions.

    Returns a dict with keys ``emails, phones, amounts, invoice_ids, ticket_ids,
    dates, urls, role, max_amount, earliest_date``. Missing values are empty/None.
    """
    text = f"{email.get('subject', '')}\n{email.get('body', '')}"
    amounts = [float(m.replace(",", "")) for m in MONEY_RE.findall(text)]
    dates = sorted(set(DATE_RE.findall(text)))
    role = None
    for rx in (ROLE_RE, ROLE_SUBJ_RE):
        m = rx.search(text)
        if m:
            role = m.group(1).strip()
            break
    return {
        "emails": sorted(set(EMAIL_RE.findall(text)) - {email.get("from_email")}),
        "phones": sorted(set(PHONE_RE.findall(text))),
        "amounts": amounts,
        "invoice_ids": sorted(set(INVOICE_RE.findall(text))),
        "ticket_ids": sorted(set(TICKET_RE.findall(text))),
        "dates": dates,
        "urls": sorted(set(URL_RE.findall(text))),
        "role": role,
        "max_amount": max(amounts) if amounts else None,
        "earliest_date": dates[0] if dates else None,
    }


def priority_score(email: dict[str, Any], params: dict[str, Any]) -> tuple[int, list[str]]:
    """Score 0-100 plus the list of reasons that contributed (for auditability).

    ``params`` comes from the workflow YAML: ``category_base``, ``keywords``,
    ``keyword_points``, ``keyword_cap``, ``amount_tiers``, ``deadline_days``,
    ``deadline_points``, ``vip_domains``, ``vip_points``.
    """
    cat = email["predicted_category"]
    if cat == "spam":
        return 0, ["spam: forced to 0"]
    score = float(params["category_base"].get(cat, 20))
    reasons = [f"base[{cat}]={int(score)}"]
    text = f"{email['subject']} {email['body']}".lower()
    hits = [k for k in params["keywords"] if re.search(rf"\b{re.escape(k)}\b", text)]
    if hits:
        pts = min(params["keyword_cap"], params["keyword_points"] * len(hits))
        score += pts
        reasons.append(f"keywords{hits}=+{pts}")
    ent = email.get("entities", {})
    amt = ent.get("max_amount")
    if amt:
        for tier in sorted(params["amount_tiers"], key=lambda t: -t["min"]):
            if amt >= tier["min"]:
                score += tier["points"]
                reasons.append(f"amount>={tier['min']}=+{tier['points']}")
                break
    if ent.get("earliest_date"):
        received = datetime.fromisoformat(email["received_at"]).date()
        days = (datetime.fromisoformat(ent["earliest_date"]).date() - received).days
        if 0 <= days <= params["deadline_days"]:
            score += params["deadline_points"]
            reasons.append(f"deadline_in_{days}d=+{params['deadline_points']}")
    domain = email["from_email"].split("@")[-1]
    if domain in params["vip_domains"]:
        score += params["vip_points"]
        reasons.append(f"vip_client=+{params['vip_points']}")
    return int(min(100, round(score))), reasons


def bucket(score: int, thresholds: dict[str, int]) -> str:
    """Map a score to P1..P4 using descending thresholds like ``{P1: 70, P2: 50, P3: 30}``."""
    for name, cut in sorted(thresholds.items(), key=lambda kv: -kv[1]):
        if score >= cut:
            return name
    return "P4"


def route(email: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """Apply routing rules: category queue, review gate for low confidence, escalation for P1."""
    cat = email["predicted_category"]
    rule = params["queues"][cat]
    needs_review = email["confidence"] < params["min_confidence"]
    queue = params["review_queue"] if needs_review else rule["queue"]
    notify = [rule["owner"]]
    if email["priority"] in params.get("escalate_priorities", []) and not needs_review:
        notify.append(params["escalation_channel"])
    return {
        "queue": queue,
        "owner": rule["owner"],
        "notify": notify,
        "sla_hours": params["sla_hours"][email["priority"]],
        "needs_review": needs_review,
    }
