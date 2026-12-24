"""Reply-draft generation. Drafts are templates written to disk; nothing is ever sent.

Two providers:

* ``offline`` (default, tested): deterministic string templates filled with extracted entities.
* ``claude`` (optional, untested in CI): asks Claude to polish the template. Needs the
  ``anthropic`` package and credentials (``ANTHROPIC_API_KEY``). Falls back to the
  offline template on any problem, so the pipeline never breaks.
"""
from __future__ import annotations

import os
from typing import Any

DRAFT_BANNER = "[DRAFT - NOT SENT - requires human review before sending]"

TEMPLATES: dict[str, str] = {
    "sales_lead": (
        "Hi {first_name},\n\nThank you for thinking of Brightloom Creative Studio{service_clause}. "
        "{budget_clause}We would love to learn more. Could we book a 30-minute discovery call this week?"
        "\n\nKind regards,\nBrightloom New Business"
    ),
    "support": (
        "Hi {first_name},\n\nThanks for reporting this{ticket_clause}. Our support engineer is looking into it "
        "and will update you within {sla_hours} hours. If anything changes, reply to this email."
        "\n\nBest,\nBrightloom Support"
    ),
    "billing": (
        "Hi {first_name},\n\nThank you for your message{invoice_clause}. Our finance team is reviewing it "
        "and will get back to you within {sla_hours} hours.\n\nBest regards,\nBrightloom Accounts"
    ),
    "partnership": (
        "Hi {first_name},\n\nThanks for reaching out about a possible collaboration. Our partnerships lead "
        "will review your idea and suggest a time to talk.\n\nWarm regards,\nBrightloom Partnerships"
    ),
    "job_application": (
        "Hi {first_name},\n\nThank you for applying{role_clause} at Brightloom Creative Studio. We review "
        "applications weekly and will contact shortlisted candidates within two weeks.\n\nBest,\nBrightloom Hiring"
    ),
}


def offline_draft(email: dict[str, Any]) -> str | None:
    """Fill the category template. Returns ``None`` for spam (no reply drafted)."""
    cat = email["predicted_category"]
    if cat not in TEMPLATES:
        return None
    ent = email.get("entities", {})
    first = email["from_name"].split()[0] if email.get("from_name") else "there"
    amt = ent.get("max_amount")
    body = TEMPLATES[cat].format(
        first_name=first,
        service_clause="",
        budget_clause=f"We noted a budget of about ${amt:,.0f}. " if amt and cat == "sales_lead" else "",
        ticket_clause=f" (ticket {ent['ticket_ids'][0]})" if ent.get("ticket_ids") else "",
        invoice_clause=f" about invoice {ent['invoice_ids'][0]}" if ent.get("invoice_ids") else "",
        role_clause=f" for the {ent['role']} role" if ent.get("role") else "",
        sla_hours=email.get("sla_hours", 24),
    )
    return f"{DRAFT_BANNER}\nSubject: Re: {email['subject']}\n\n{body}"


class ClaudeDrafter:
    """Optional adapter that rewrites the offline template with Claude.

    Uses model ``claude-sonnet-5-5`` (configurable) through the official ``anthropic``
    SDK. Server-side refusal fallbacks are enabled. Any error, refusal or missing
    credential returns the offline template unchanged, tagged with the reason.
    """

    def __init__(self, model: str = "claude-sonnet-5-5", max_tokens: int = 1024) -> None:
        self.model = model
        self.max_tokens = max_tokens
        self._client: Any = None
        self.unavailable_reason: str | None = None
        if not os.environ.get("ANTHROPIC_API_KEY"):
            self.unavailable_reason = "ANTHROPIC_API_KEY not set"
            return
        try:
            import anthropic  # optional dependency
        except ImportError:
            self.unavailable_reason = "anthropic package not installed"
            return
        self._client = anthropic.Anthropic()

    @property
    def available(self) -> bool:
        return self._client is not None

    def draft(self, email: dict[str, Any]) -> tuple[str | None, str]:
        """Return ``(draft_text, provider_used)``."""
        base = offline_draft(email)
        if base is None or not self.available:
            return base, f"offline ({self.unavailable_reason or 'no reply for category'})"
        prompt = (
            "You write short, polite reply drafts for a creative agency's shared inbox. "
            "Rewrite the template below so it responds to the customer's email specifically. "
            "Do not promise prices, dates or refunds. Keep under 120 words. Return only the reply body.\n\n"
            f"<customer_email>\nSubject: {email['subject']}\n{email['body']}\n</customer_email>\n\n"
            f"<template>\n{base}\n</template>"
        )
        try:
            resp = self._client.beta.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                messages=[{"role": "user", "content": prompt}],
            )
            if resp.stop_reason == "refusal":
                return base, "offline (claude refusal)"
            text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
            if not text:
                return base, "offline (empty claude reply)"
            return f"{DRAFT_BANNER}\nSubject: Re: {email['subject']}\n\n{text}", f"claude:{self.model}"
        except Exception as exc:  # noqa: BLE001 - never break the pipeline on LLM errors
            return base, f"offline (claude error: {type(exc).__name__})"
