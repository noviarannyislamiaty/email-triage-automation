"""Synthetic shared-inbox generator for the fictional agency "Brightloom Creative Studio".

Every name, company and domain is invented. Domains use the reserved ``.example``
TLD so nothing can resolve to a real organisation. Generation is fully seeded.
"""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

CATEGORIES: list[str] = [
    "sales_lead",
    "support",
    "billing",
    "spam",
    "partnership",
    "job_application",
]
URGENCIES: list[str] = ["low", "medium", "high"]

FIRST_NAMES = [
    "Ayla", "Bram", "Cleo", "Dario", "Esme", "Femi", "Greta", "Hiro", "Ines", "Jonah",
    "Kira", "Lukas", "Mira", "Nnamdi", "Oona", "Priya", "Quinn", "Rafael", "Sanne", "Tomas",
    "Uma", "Viktor", "Wren", "Yusuf", "Zara", "Ilse", "Mateo", "Noor", "Sol", "Teodora",
]
LAST_NAMES = [
    "Achterberg", "Bellweather", "Castellano", "Dunmore", "Eriksen", "Fairhaven", "Galloway",
    "Holloway", "Ishikawa", "Jansen", "Kowalczyk", "Lindqvist", "Marchetti", "Novak",
    "Okonkwo", "Pemberton", "Quintero", "Rosales", "Sorensen", "Thackeray", "Valdivia", "Wexley",
]
COMPANY_A = ["Harborlight", "Quillmere", "Tessaro", "Ambervale", "Northcrest", "Fennick",
             "Lumora", "Orchard & Vine", "Copperleaf", "Silvermoss", "Brackenridge", "Juniper Row"]
COMPANY_B = ["Home Goods", "Dental Group", "Bikes", "Analytics", "Coffee Roasters", "Legal",
             "Outdoor Co", "Architects", "Bakery", "Fitness", "Labs", "Travel"]
SERVICES = ["website redesign", "brand identity refresh", "SEO audit", "product launch video",
            "e-commerce build", "social media campaign", "packaging design"]
SITES = ["client portal", "online store", "booking page", "landing page", "blog", "checkout"]
ISSUES = ["the contact form returns an error", "images are not loading", "checkout shows a blank page",
          "the site is down", "login keeps failing", "the mobile menu does not open",
          "the newsletter signup is broken"]
ROLES = ["Junior Designer", "Motion Designer", "Frontend Developer", "Copywriter",
         "Project Manager", "UX Researcher"]
PARTNER_TYPES = ["co-marketing campaign", "referral partnership", "white-label development deal",
                 "joint webinar series", "reseller agreement"]
SPAM_PRODUCTS = ["crypto signals", "guaranteed backlinks", "miracle diet pills", "a free cruise",
                 "10,000 followers", "a wire transfer inheritance"]

# Existing clients: the YAML marks these domains as VIP for priority scoring.
VIP_COMPANIES = ["Harborlight Home Goods", "Lumora Bikes", "Quillmere Legal"]

AGENCY = "Brightloom Creative Studio"


def _slug(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def _company(rng: random.Random) -> str:
    return f"{rng.choice(COMPANY_A)} {rng.choice(COMPANY_B)}"


def _person(rng: random.Random) -> tuple[str, str]:
    return rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES)


def _phone(rng: random.Random) -> str:
    return f"+1-555-{rng.randint(100, 999)}-{rng.randint(1000, 9999)}"


def _date_str(d: datetime) -> str:
    return d.strftime("%Y-%m-%d")


URGENT_CUES = {
    "high": ["This is urgent.", "We need this ASAP.", "Please treat this as critical.",
             "Can someone look at this today?", "This is blocking us right now."],
    "medium": ["Would be great to hear back this week.", "No rush, but soon would help.",
               "Could you reply in the next few days?"],
    "low": ["Whenever you have a moment.", "No hurry at all.", "Just keeping you in the loop."],
}

# Neutral filler shared by every category, so the classifier cannot rely on length alone.
FILLER = [
    "Hope your week is going well.",
    "Thanks for your time.",
    "Happy to jump on a call if that is easier.",
    "Let me know if you need anything else from me.",
    "I was referred by a friend who worked with your team.",
    "Looking forward to your reply.",
]

# Distractor sentences borrowed from other categories (label noise in the wording).
DISTRACTORS = {
    "sales_lead": "We may also want a quote for a new project later.",
    "support": "Separately, the site felt a bit slow yesterday.",
    "billing": "Also, please confirm our billing address is still correct.",
    "partnership": "We would love to collaborate on something bigger one day.",
    "job_application": "By the way, are you hiring at the moment?",
    "spam": "Click here to unsubscribe.",
}


HARD_RATE = 0.2
CONFUSABLE = {"sales_lead": "partnership", "partnership": "sales_lead", "support": "billing",
              "billing": "support", "job_application": "partnership", "spam": "sales_lead"}
HARD_BODIES = {
    "sales_lead": ["How much would you charge for something like what you did for your last client?",
                   "We might want to work with you next quarter, what does a project usually cost?",
                   "Do you take on smaller projects? We have a limited amount to spend."],
    "support": ["The page you built for us is acting strange again, can someone check?",
                "Our team cannot get into the portal, is something wrong on your side?",
                "Something broke after your last change, please have a look."],
    "billing": ["How much do we still owe you for the last project?",
                "Our finance person cannot get into the invoice portal, can you resend the amount?",
                "Can you check whether our last payment went through?"],
    "partnership": ["We would like to work with you on something that benefits both our clients.",
                    "Could our teams collaborate on a project together? We have complementary skills.",
                    "We have an audience that might fit your services, interested in a joint offer?"],
    "job_application": ["I am a freelancer and would love to collaborate with your team on projects.",
                        "Are you open to working with someone like me? I have attached some past work.",
                        "I would like to join your team, I can start next month."],
    "spam": ["We help agencies like yours get more clients, would you like to work with us? Reply YES.",
             "Your website has 37 errors. We can fix them for a small fee, payment details attached.",
             "Partner with us and earn passive income from every client you refer."],
}


def _make_email(rng: random.Random, category: str, urgency: str, received: datetime) -> dict[str, Any]:
    first, last = _person(rng)
    company = rng.choice(VIP_COMPANIES) if (urgency == "high" and rng.random() < 0.35) else _company(rng)
    domain = f"{_slug(company)}.example"
    sender = f"{first.lower()}.{last.lower()}@{domain}"
    deadline = received + timedelta(days=rng.randint(1, 3) if urgency == "high" else rng.randint(5, 30))
    phone = _phone(rng)
    sig = f"\n\nBest,\n{first} {last}\n{company}\n{phone}"
    cue = rng.choice(URGENT_CUES[urgency]) if rng.random() < 0.8 else ""
    filler = rng.choice(FILLER)

    if category == "sales_lead":
        service = rng.choice(SERVICES)
        budget = rng.choice([4500, 8000, 12000, 18000, 25000, 40000, 65000]) * (2 if urgency == "high" else 1)
        subject = rng.choice([f"Quote request: {service}", f"Inquiry: {service}",
                              f"Looking for an agency for our {service}", "New project inquiry"])
        body = (f"Hi {AGENCY} team,\n\n{filler} We are {company} and we are looking for help with a {service}. "
                f"Our budget is around ${budget:,} and we would like to launch by {_date_str(deadline)}. "
                f"Could you send a proposal and your rates? {cue}")
    elif category == "support":
        ticket = f"TCK-{rng.randint(10000, 99999)}"
        site = rng.choice(SITES)
        issue = rng.choice(ISSUES[3:4] if urgency == "high" and rng.random() < 0.4 else ISSUES)
        subject = rng.choice([f"[{ticket}] Problem with our {site}", f"Bug: {issue}",
                              f"Help needed - {site} issue", f"Support request {ticket}"])
        body = (f"Hello,\n\nOn our {site}, {issue}. Reference {ticket}. "
                f"It started on {_date_str(received)} after the last update. {cue} {filler}")
    elif category == "billing":
        inv = f"INV-2026-{rng.randint(1000, 9999)}"
        amount = rng.randint(800, 22000) + rng.choice([0, 0.5, 0.75])
        overdue = urgency == "high" and rng.random() < 0.6
        subject = rng.choice([f"Question about invoice {inv}", f"Payment for {inv}",
                              f"{'Overdue: ' if overdue else ''}Invoice {inv}", "Billing question"])
        body = (f"Hi accounts team,\n\nRegarding invoice {inv} for ${amount:,.2f}"
                f"{' which is now overdue' if overdue else ''}. "
                f"{rng.choice(['Could you send a corrected copy with our VAT number?', 'We were charged twice, can you issue a refund?', 'Can we split the payment into two instalments?', 'Please confirm the payment due date.'])} "
                f"Payment due {_date_str(deadline)}. {cue} {filler}")
    elif category == "spam":
        product = rng.choice(SPAM_PRODUCTS)
        url = f"http://{rng.choice(['cl1ck-prize', 'best-deals-now', 'win-big-today', 'seo-rank-boost'])}.example/{rng.randint(100, 999)}"
        subject = rng.choice([f"CONGRATULATIONS you won {product}!!!", f"Limited offer: {product}",
                              f"URGENT: claim {product} now", f"Re: your account ({product})"])
        body = (f"Dear friend,\n\nYou have been selected to receive {product}. Act now, offer expires today! "
                f"Visit {url} to claim. {rng.choice(['100% free, no risk.', 'Reply with your bank details.', 'Unsubscribe anytime.'])}")
        sender = f"promo{rng.randint(10, 999)}@{rng.choice(['mailblast', 'offers-daily', 'promo-hub'])}.example"
        first, last, company = "Promo", "Team", "Unknown"
        urgency = "low"
    elif category == "partnership":
        ptype = rng.choice(PARTNER_TYPES)
        subject = rng.choice([f"Partnership idea: {ptype}", f"Proposal for a {ptype}",
                              "Collaboration opportunity", f"Exploring a {ptype} with {AGENCY}"])
        body = (f"Hi there,\n\nI lead partnerships at {company}. We think a {ptype} between our teams "
                f"could work well for both audiences. Would you be open to a call before {_date_str(deadline)}? "
                f"{cue} {filler}")
    elif category == "job_application":
        role = rng.choice(ROLES)
        years = rng.randint(1, 9)
        subject = rng.choice([f"Application: {role}", f"{role} position - {first} {last}",
                              f"Applying for the {role} role", "Open application"])
        body = (f"Dear hiring team,\n\nI would like to apply for the {role} position. I have {years} years of "
                f"experience and my portfolio is at https://portfolio.{_slug(first + last)}.example. "
                f"My CV is attached. {cue} {filler}")
        company = ""
    else:  # pragma: no cover - guarded by CATEGORIES
        raise ValueError(category)

    if category != "spam" and rng.random() < HARD_RATE:
        # Hard case: short, vague message whose wording overlaps other categories.
        subject = rng.choice(["Quick question", "Following up", "Hello", "Re: our conversation", "Question"])
        # 30% of hard cases borrow the wording of a confusable category: deliberate,
        # irreducible ambiguity so the classifier cannot be perfect.
        hint = category if rng.random() < 0.7 else CONFUSABLE[category]
        body = f"Hi,\n\n{rng.choice(HARD_BODIES[hint])} {cue} {filler}"
    elif category == "spam" and rng.random() < HARD_RATE:
        subject = rng.choice(["Partnership opportunity", "Quick question about your website", "Invoice attached"])
        body = f"Hi,\n\n{rng.choice(HARD_BODIES['spam'])} {filler}"
    if rng.random() < 0.12:
        other = rng.choice([c for c in CATEGORIES if c != category])
        body += " " + DISTRACTORS[other]
    if category != "spam":
        body += sig

    return {
        "from_name": f"{first} {last}",
        "from_email": sender,
        "company": company,
        "subject": subject,
        "body": body,
        "received_at": received.isoformat(timespec="minutes"),
        "category": category,
        "urgency": urgency,
    }


URGENCY_WEIGHTS = {
    "sales_lead": [0.35, 0.40, 0.25],
    "support": [0.20, 0.40, 0.40],
    "billing": [0.30, 0.45, 0.25],
    "spam": [1.0, 0.0, 0.0],
    "partnership": [0.55, 0.35, 0.10],
    "job_application": [0.75, 0.22, 0.03],
}


def generate_emails(n_per_category: int = 80, seed: int = 42, test_size: float = 0.3,
                    start: str = "2026-12-07", days: int = 5) -> list[dict[str, Any]]:
    """Return a seeded list of synthetic emails with a stratified train/test split.

    Args:
        n_per_category: emails generated for each of the six categories.
        seed: RNG seed; the same seed always yields the same dataset.
        test_size: fraction of each category assigned to the ``test`` split.
        start: first day of the simulated inbox (ISO date).
        days: number of business days the inbox spans.
    """
    rng = random.Random(seed)
    t0 = datetime.fromisoformat(start)
    emails: list[dict[str, Any]] = []
    for category in CATEGORIES:
        rows = []
        for _ in range(n_per_category):
            urgency = rng.choices(URGENCIES, weights=URGENCY_WEIGHTS[category])[0]
            received = t0 + timedelta(days=rng.randrange(days), hours=rng.randint(7, 19), minutes=rng.randint(0, 59))
            rows.append(_make_email(rng, category, urgency, received))
        n_test = round(len(rows) * test_size)
        idx = list(range(len(rows)))
        rng.shuffle(idx)
        test_idx = set(idx[:n_test])
        for i, row in enumerate(rows):
            row["split"] = "test" if i in test_idx else "train"
        emails.extend(rows)
    rng.shuffle(emails)
    emails.sort(key=lambda e: e["received_at"])
    for i, e in enumerate(emails, start=1):
        e["id"] = f"MSG-{i:04d}"
    return [{"id": e.pop("id"), **e} for e in emails]


def write_dataset(path: Path, **kwargs: Any) -> list[dict[str, Any]]:
    """Generate the dataset and write it as pretty JSON to ``path``."""
    emails = generate_emails(**kwargs)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(emails, indent=2), encoding="utf-8")
    return emails


def to_eml(email: dict[str, Any]) -> str:
    """Render one email record as an RFC-822 style ``.eml`` text (for samples)."""
    return (f"From: {email['from_name']} <{email['from_email']}>\n"
            f"To: hello@brightloom.example\nSubject: {email['subject']}\n"
            f"Date: {email['received_at']}\nMessage-ID: <{email['id']}@brightloom.example>\n\n{email['body']}\n")
