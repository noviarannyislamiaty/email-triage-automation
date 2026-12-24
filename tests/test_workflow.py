import copy
import csv
import json

import pytest

from triage.drafts import DRAFT_BANNER, ClaudeDrafter, offline_draft
from triage.n8n_export import to_n8n
from triage.workflow import LOG_COLUMNS, WorkflowError, validate_workflow


def test_validation_rejects_bad_graphs(spec):
    bad = copy.deepcopy(spec)
    bad["nodes"][0]["type"] = "does.not.exist"
    with pytest.raises(WorkflowError):
        validate_workflow(bad)
    cyc = copy.deepcopy(spec)
    cyc["connections"].append(["digest", "ingest"])
    with pytest.raises(WorkflowError, match="cycle"):
        validate_workflow(cyc)
    assert validate_workflow(spec)[0] == "ingest"


def test_full_run_outputs(run_ctx):
    s = run_ctx.artifacts["summary"]
    assert s["n_inbox"] == 144 and s["n_train"] == 336
    assert s["classification"]["accuracy"] > 0.85
    assert [n["id"] for n in s["nodes"]] == ["ingest", "classify", "extract", "priority",
                                              "route", "draft", "log", "digest"]
    with open(run_ctx.output_dir / "triage_log.csv", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 144 and list(rows[0].keys()) == LOG_COLUMNS
    assert (run_ctx.output_dir / "triage_sheet.xlsx").exists()
    saved = json.loads((run_ctx.output_dir / "run_summary.json").read_text())
    assert saved["routing"] == s["routing"]


def test_drafts_are_never_sent_and_spam_gets_none(run_ctx):
    for item in run_ctx.items:
        if item["predicted_category"] == "spam" or item["needs_review"]:
            assert item["draft"] is None
        else:
            assert item["draft"].startswith(DRAFT_BANNER)
    files = list((run_ctx.output_dir / "drafts").glob("*.txt"))
    assert len(files) == sum(bool(i["draft"]) for i in run_ctx.items)


def test_digest_counts_match(run_ctx):
    digest = run_ctx.artifacts["digest"]
    assert sum(d["total"] for d in digest.values()) == len(run_ctx.items)
    md = (run_ctx.output_dir / "daily_digest.md").read_text()
    assert md.count("## Daily digest") == len(digest)


def test_offline_draft_fills_entities():
    e = {"predicted_category": "billing", "from_name": "Ada Lovell", "subject": "Invoice",
         "entities": {"invoice_ids": ["INV-2026-0001"]}, "sla_hours": 8}
    text = offline_draft(e)
    assert "Hi Ada" in text and "INV-2026-0001" in text and "8 hours" in text


def test_claude_adapter_falls_back_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    d = ClaudeDrafter()
    assert not d.available
    e = {"predicted_category": "support", "from_name": "Bo Ng", "subject": "Bug", "entities": {}}
    text, provider = d.draft(e)
    assert text.startswith(DRAFT_BANNER) and provider.startswith("offline")


def test_n8n_export_structure(spec):
    wf = to_n8n(spec)
    names = {n["name"] for n in wf["nodes"]}
    assert len(wf["nodes"]) == len(spec["nodes"])
    for src, conn in wf["connections"].items():
        assert src in names
        assert all(t["node"] in names for t in conn["main"][0])
    assert all(n["type"].startswith("n8n-nodes-base.") for n in wf["nodes"])
    assert not any("emailSend" in n["type"] for n in wf["nodes"])  # nothing ever sends
