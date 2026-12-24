"""Export the local YAML workflow as an n8n-compatible workflow JSON *sketch*.

The JSON follows n8n's import format (``nodes`` + ``connections`` keyed by node name).
Python-specific steps become Code / HTTP Request nodes that would call this package
exposed as a small service; the ``notes`` field of every node says which local node
it maps to. It has not been imported into a live n8n instance in this project.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# local node type -> (n8n display name, n8n node type, typeVersion, parameters, note)
N8N_MAP: dict[str, tuple[str, str, float, dict[str, Any], str]] = {
    "ingest.json": ("Read Shared Inbox (IMAP)", "n8n-nodes-base.emailReadImap", 2,
                    {"mailbox": "INBOX", "format": "resolved", "options": {}},
                    "Local: ingest.json reads data/emails.json. In n8n, IMAP trigger on the shared inbox."),
    "classify.tfidf_logreg": ("Classify Category", "n8n-nodes-base.httpRequest", 4.2,
                              {"method": "POST", "url": "={{$env.TRIAGE_API}}/classify",
                               "sendBody": True, "specifyBody": "json",
                               "jsonBody": "={{ {subject: $json.subject, body: $json.text} }}"},
                              "Local: classify.tfidf_logreg (TF-IDF + LogisticRegression)."),
    "extract.regex": ("Extract Entities", "n8n-nodes-base.code", 2,
                      {"language": "javaScript",
                       "jsCode": "// port of triage/enrich.py extract_entities()\nreturn $input.all();"},
                      "Local: extract.regex (invoice/ticket ids, amounts, dates, phones, URLs)."),
    "priority.score": ("Priority Score", "n8n-nodes-base.code", 2,
                       {"language": "javaScript",
                        "jsCode": "// port of triage/enrich.py priority_score() + bucket()\nreturn $input.all();"},
                       "Local: priority.score (weights from YAML)."),
    "route.rules": ("Route by Category", "n8n-nodes-base.switch", 3,
                    {"mode": "rules", "rules": {"values": []}},
                    "Local: route.rules. One Switch output per queue + human-review fallback."),
    "draft.template": ("Create Reply Draft", "n8n-nodes-base.code", 2,
                       {"language": "javaScript",
                        "jsCode": "// template fill; output saved as draft only, never sent\nreturn $input.all();"},
                       "Local: draft.template. Drafts are NEVER sent; a human sends from the mail client."),
    "log.sheet": ("Log to Sheet", "n8n-nodes-base.googleSheets", 4.5,
                  {"operation": "append", "documentId": "=REPLACE_WITH_SHEET_ID", "sheetName": "triage_log"},
                  "Local: log.sheet writes outputs/triage_log.csv and triage_sheet.xlsx."),
    "digest.daily": ("Daily Digest", "n8n-nodes-base.code", 2,
                     {"language": "javaScript", "jsCode": "// aggregate by day\nreturn $input.all();"},
                     "Local: digest.daily writes outputs/daily_digest.md. In n8n, run from a Schedule Trigger."),
}


def to_n8n(spec: dict[str, Any]) -> dict[str, Any]:
    """Convert a validated local workflow spec to an n8n workflow dict."""
    names: dict[str, str] = {}
    nodes = []
    for i, n in enumerate(spec["nodes"]):
        name, ntype, ver, params, note = N8N_MAP[n["type"]]
        names[n["id"]] = name
        nodes.append({
            "id": f"node-{i + 1}",
            "name": name,
            "type": ntype,
            "typeVersion": ver,
            "position": [240 + 220 * i, 300],
            "parameters": params,
            "notes": f"{note} (local id: {n['id']})",
        })
    connections: dict[str, Any] = {}
    for src, dst in spec.get("connections", []):
        connections.setdefault(names[src], {"main": [[]]})["main"][0].append(
            {"node": names[dst], "type": "main", "index": 0})
    return {
        "name": f"{spec['name']} (n8n sketch)",
        "nodes": nodes,
        "connections": connections,
        "active": False,
        "settings": {"executionOrder": "v1"},
        "meta": {"generatedFrom": "workflows/triage_workflow.yaml",
                 "note": "Sketch for documentation; not imported/tested in a live n8n instance."},
    }


def export_n8n(spec: dict[str, Any], path: Path) -> dict[str, Any]:
    data = to_n8n(spec)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data
