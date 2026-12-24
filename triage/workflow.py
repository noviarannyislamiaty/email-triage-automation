"""Declarative workflow engine: loads a YAML graph of nodes and runs them in order.

Each node type is a function ``(ctx, params) -> None`` registered in ``NODE_TYPES``.
``ctx`` is a :class:`RunContext` holding the email items flowing through the graph and
artifacts (model, metrics, output paths). This mirrors how n8n/Zapier pass items
between steps, but stays local and testable.
"""
from __future__ import annotations

import csv
import json
import time
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import yaml

from .classifier import EmailClassifier, evaluate
from .data_gen import CATEGORIES
from .drafts import ClaudeDrafter, offline_draft
from .enrich import bucket, extract_entities, priority_score, route


class WorkflowError(ValueError):
    """Raised for invalid workflow definitions."""


@dataclass
class RunContext:
    base_dir: Path
    output_dir: Path
    items: list[dict[str, Any]] = field(default_factory=list)
    train: list[dict[str, Any]] = field(default_factory=list)
    artifacts: dict[str, Any] = field(default_factory=dict)
    node_log: list[dict[str, Any]] = field(default_factory=list)

    def path(self, p: str) -> Path:
        q = Path(p)
        return q if q.is_absolute() else self.base_dir / q

    def out(self, name: str) -> Path:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        return self.output_dir / name


NodeFn = Callable[[RunContext, dict[str, Any]], None]
NODE_TYPES: dict[str, NodeFn] = {}


def node(type_name: str) -> Callable[[NodeFn], NodeFn]:
    def deco(fn: NodeFn) -> NodeFn:
        NODE_TYPES[type_name] = fn
        return fn
    return deco


# ---------------------------------------------------------------- nodes
@node("ingest.json")
def ingest_json(ctx: RunContext, p: dict[str, Any]) -> None:
    """Load the inbox JSON. ``split`` selects which emails are processed as the live inbox."""
    data = json.loads(ctx.path(p["path"]).read_text(encoding="utf-8"))
    split = p.get("split", "all")
    ctx.train = [e for e in data if e["split"] == "train"]
    ctx.items = [dict(e) for e in data if split == "all" or e["split"] == split]


@node("classify.tfidf_logreg")
def classify(ctx: RunContext, p: dict[str, Any]) -> None:
    """Train on the train split, label every inbox item, and evaluate against ground truth."""
    if not ctx.train:
        raise WorkflowError("classify needs training data from the ingest node")
    model = EmailClassifier(C=float(p.get("C", 4.0))).fit(ctx.train)
    for item, (label, conf) in zip(ctx.items, model.predict(ctx.items)):
        item["predicted_category"] = label
        item["confidence"] = round(conf, 4)
    ctx.artifacts["model"] = model
    if all("category" in i for i in ctx.items):
        ctx.artifacts["classification"] = evaluate(
            [i["category"] for i in ctx.items], [i["predicted_category"] for i in ctx.items],
            p.get("labels", CATEGORIES))


@node("extract.regex")
def extract(ctx: RunContext, p: dict[str, Any]) -> None:
    for item in ctx.items:
        item["entities"] = extract_entities(item)


@node("priority.score")
def priority(ctx: RunContext, p: dict[str, Any]) -> None:
    for item in ctx.items:
        score, reasons = priority_score(item, p)
        item["priority_score"] = score
        item["priority_reasons"] = reasons
        item["priority"] = bucket(score, p["thresholds"])
    # Agreement with the synthetic ground-truth urgency label (P1/P2=high, P3=medium, P4=low).
    to_urg = p.get("priority_to_urgency", {"P1": "high", "P2": "high", "P3": "medium", "P4": "low"})
    labelled = [i for i in ctx.items if "urgency" in i]
    if labelled:
        hits = sum(to_urg[i["priority"]] == i["urgency"] for i in labelled)
        high = [i for i in labelled if i["urgency"] == "high"]
        ctx.artifacts["priority_eval"] = {
            "urgency_agreement": round(hits / len(labelled), 4),
            "high_urgency_recall": round(sum(to_urg[i["priority"]] == "high" for i in high) / max(1, len(high)), 4),
            "n": len(labelled),
        }


@node("route.rules")
def routing(ctx: RunContext, p: dict[str, Any]) -> None:
    for item in ctx.items:
        item.update(route(item, p))
    if all("category" in i for i in ctx.items):
        auto = [i for i in ctx.items if not i["needs_review"]]
        review = [i for i in ctx.items if i["needs_review"]]
        ctx.artifacts["routing_eval"] = {
            "auto_routed": len(auto),
            "auto_routed_correct_rate": round(sum(i["category"] == i["predicted_category"] for i in auto)
                                              / max(1, len(auto)), 4),
            "sent_to_review": len(review),
            "review_items_misclassified": sum(i["category"] != i["predicted_category"] for i in review),
        }


@node("draft.template")
def draft(ctx: RunContext, p: dict[str, Any]) -> None:
    """Write reply drafts to ``outputs/drafts/`` (one .txt per email). Never sends anything."""
    provider = p.get("provider", "offline")
    drafter = ClaudeDrafter(model=p.get("model", "claude-sonnet-5-5")) if provider == "claude" else None
    draft_dir = ctx.out(p.get("dir", "drafts"))
    draft_dir.mkdir(parents=True, exist_ok=True)
    for old in draft_dir.glob("*.txt"):
        old.unlink()
    used: Counter[str] = Counter()
    for item in ctx.items:
        if item.get("needs_review") and not p.get("draft_for_review_items", False):
            text, used_by = None, "skipped (needs human review)"
        elif drafter is not None:
            text, used_by = drafter.draft(item)
        else:
            text = offline_draft(item)
            used_by = "offline" if text else "none (no reply for category)"
        item["draft_provider"] = used_by
        item["draft"] = text
        if text:
            (draft_dir / f"{item['id']}.txt").write_text(text, encoding="utf-8")
        used[used_by.split(" (")[0]] += 1
    ctx.artifacts["drafts"] = dict(used)


LOG_COLUMNS = ["id", "received_at", "from_email", "subject", "category", "predicted_category",
               "confidence", "urgency", "priority_score", "priority", "queue", "owner", "sla_hours",
               "needs_review", "entities", "priority_reasons", "draft_provider", "draft_preview"]


def _row(item: dict[str, Any]) -> dict[str, Any]:
    ent = {k: v for k, v in item.get("entities", {}).items() if v not in (None, [], "")}
    preview = (item.get("draft") or "").replace("\n", " ")[:140]
    return {**{c: item.get(c, "") for c in LOG_COLUMNS},
            "entities": json.dumps(ent), "priority_reasons": "; ".join(item.get("priority_reasons", [])),
            "draft_preview": preview}


@node("log.sheet")
def log_sheet(ctx: RunContext, p: dict[str, Any]) -> None:
    """Append-style triage log as CSV plus a formatted .xlsx "Sheets" export."""
    rows = [_row(i) for i in ctx.items]
    csv_path = ctx.out(p.get("csv", "triage_log.csv"))
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=LOG_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    ctx.artifacts["log_csv"] = str(csv_path)
    if p.get("xlsx"):
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill

        wb = Workbook()
        ws = wb.active
        ws.title = "triage_log"
        ws.append(LOG_COLUMNS)
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1F3A5F")
        for r in rows:
            ws.append([r[c] for c in LOG_COLUMNS])
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        xlsx_path = ctx.out(p["xlsx"])
        wb.save(xlsx_path)
        ctx.artifacts["log_xlsx"] = str(xlsx_path)


@node("digest.daily")
def digest(ctx: RunContext, p: dict[str, Any]) -> None:
    """Build one markdown digest per received day and a JSON summary of all days."""
    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in ctx.items:
        by_day[item["received_at"][:10]].append(item)
    summary = {}
    sections = []
    for day in sorted(by_day):
        items = by_day[day]
        cats = Counter(i["predicted_category"] for i in items)
        pri = Counter(i["priority"] for i in items)
        urgent = sorted([i for i in items if i["priority"] in ("P1", "P2")], key=lambda i: -i["priority_score"])
        review = [i for i in items if i["needs_review"]]
        summary[day] = {"total": len(items), "by_category": dict(cats), "by_priority": dict(pri),
                        "needs_review": len(review), "drafts_ready": sum(bool(i.get("draft")) for i in items)}
        lines = [f"## Daily digest - {day}", "",
                 f"**{len(items)} emails** | P1: {pri.get('P1', 0)} | P2: {pri.get('P2', 0)} | "
                 f"needs review: {len(review)} | drafts ready: {summary[day]['drafts_ready']}", "",
                 "| Category | Count |", "|---|---|"]
        lines += [f"| {c} | {cats.get(c, 0)} |" for c in CATEGORIES]
        lines += ["", "### Top priority (P1/P2)", ""]
        lines += [f"- `{i['priority']}` {i['priority_score']:>3} - {i['subject']} -> {i['queue']} "
                  f"(SLA {i['sla_hours']}h)" for i in urgent[: p.get("top_n", 8)]] or ["- none"]
        lines += ["", "### Human review queue", ""]
        lines += [f"- {i['id']}: {i['subject']} (best guess {i['predicted_category']}, conf {i['confidence']:.2f})"
                  for i in review] or ["- none"]
        sections.append("\n".join(lines))
    ctx.out(p.get("markdown", "daily_digest.md")).write_text(
        "# Brightloom shared inbox - daily digests\n\n" + "\n\n".join(sections) + "\n", encoding="utf-8")
    ctx.artifacts["digest"] = summary


# ---------------------------------------------------------------- engine
def load_workflow(path: Path) -> dict[str, Any]:
    spec = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    validate_workflow(spec)
    return spec


def validate_workflow(spec: dict[str, Any]) -> list[str]:
    """Check node types/ids and connections; return a topological order of node ids."""
    nodes = spec.get("nodes") or []
    ids = [n["id"] for n in nodes]
    if len(ids) != len(set(ids)):
        raise WorkflowError("duplicate node ids")
    for n in nodes:
        if n["type"] not in NODE_TYPES:
            raise WorkflowError(f"unknown node type: {n['type']}")
    indeg = {i: 0 for i in ids}
    adj: dict[str, list[str]] = {i: [] for i in ids}
    for src, dst in spec.get("connections", []):
        if src not in indeg or dst not in indeg:
            raise WorkflowError(f"connection references unknown node: {src}->{dst}")
        adj[src].append(dst)
        indeg[dst] += 1
    queue = deque(i for i in ids if indeg[i] == 0)
    order: list[str] = []
    while queue:
        cur = queue.popleft()
        order.append(cur)
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    if len(order) != len(ids):
        raise WorkflowError("workflow has a cycle")
    return order


def run_workflow(spec: dict[str, Any], base_dir: Path, output_dir: Path | None = None) -> RunContext:
    """Execute every node in topological order and write ``run_summary.json``."""
    order = validate_workflow(spec)
    by_id = {n["id"]: n for n in spec["nodes"]}
    ctx = RunContext(base_dir=Path(base_dir), output_dir=Path(output_dir or Path(base_dir) / "outputs"))
    for nid in order:
        n = by_id[nid]
        t0 = time.perf_counter()
        NODE_TYPES[n["type"]](ctx, n.get("params", {}))
        ctx.node_log.append({"id": nid, "type": n["type"], "items_out": len(ctx.items),
                             "ms": round((time.perf_counter() - t0) * 1000, 1)})
    summary = {
        "workflow": spec.get("name"),
        "n_train": len(ctx.train),
        "n_inbox": len(ctx.items),
        "nodes": ctx.node_log,
        "classification": ctx.artifacts.get("classification"),
        "priority_eval": ctx.artifacts.get("priority_eval"),
        "routing_eval": ctx.artifacts.get("routing_eval"),
        "routing": dict(Counter(i.get("queue") for i in ctx.items)),
        "priority_counts": dict(sorted(Counter(i.get("priority") for i in ctx.items).items())),
        "needs_review": sum(bool(i.get("needs_review")) for i in ctx.items),
        "drafts": ctx.artifacts.get("drafts"),
        "digest": ctx.artifacts.get("digest"),
    }
    ctx.out("run_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    ctx.artifacts["summary"] = summary
    return ctx
