"""Command line entry: ``python -m triage [generate|run|export-n8n|demo]``."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .data_gen import to_eml, write_dataset
from .figures import confusion_matrix_png, workflow_diagram
from .n8n_export import export_n8n
from .workflow import load_workflow, run_workflow

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WF = ROOT / "workflows" / "triage_workflow.yaml"


def generate(root: Path = ROOT, seed: int = 42, n_per_category: int = 80) -> int:
    emails = write_dataset(root / "data" / "emails.json", seed=seed, n_per_category=n_per_category)
    sample_dir = root / "data" / "eml_samples"
    sample_dir.mkdir(parents=True, exist_ok=True)
    for old in sample_dir.glob("*.eml"):
        old.unlink()
    seen: set[str] = set()
    for e in emails:  # one .eml sample per category
        if e["category"] not in seen:
            seen.add(e["category"])
            (sample_dir / f"{e['id']}_{e['category']}.eml").write_text(to_eml(e), encoding="utf-8")
    return len(emails)


def demo(root: Path = ROOT, workflow: Path = DEFAULT_WF, provider: str | None = None) -> dict:
    """Generate data (if missing), run the workflow, export n8n JSON and figures."""
    if not (root / "data" / "emails.json").exists():
        generate(root)
    spec = load_workflow(workflow)
    if provider:
        for n in spec["nodes"]:
            if n["type"] == "draft.template":
                n.setdefault("params", {})["provider"] = provider
    ctx = run_workflow(spec, base_dir=root)
    out = ctx.output_dir
    export_n8n(spec, root / "workflows" / "n8n_workflow.json")
    export_n8n(spec, out / "n8n_workflow.json")
    summary = ctx.artifacts["summary"]
    workflow_diagram(summary, out / "workflow_diagram.png")
    confusion_matrix_png(summary["classification"], out / "confusion_matrix.png")
    metrics = {k: summary[k] for k in ("n_train", "n_inbox", "classification", "priority_eval",
                                         "routing_eval", "routing", "priority_counts", "needs_review", "drafts")}
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="triage", description="Email triage workflow demo")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="write the seeded synthetic dataset")
    g.add_argument("--seed", type=int, default=42)
    g.add_argument("--per-category", type=int, default=80)
    r = sub.add_parser("demo", help="run workflow + figures + n8n export")
    r.add_argument("--workflow", type=Path, default=DEFAULT_WF)
    r.add_argument("--provider", choices=["offline", "claude"], default=None)
    sub.add_parser("export-n8n", help="write workflows/n8n_workflow.json")
    args = ap.parse_args(argv)
    if args.cmd == "generate":
        print(f"wrote {generate(seed=args.seed, n_per_category=args.per_category)} emails")
    elif args.cmd == "demo":
        s = demo(workflow=args.workflow, provider=args.provider)
        c = s["classification"]
        print(f"inbox={s['n_inbox']} train={s['n_train']} accuracy={c['accuracy']} macro_f1={c['macro_f1']}")
        print(f"priority={s['priority_eval']} routing_eval={s['routing_eval']}")
        print(f"routing={s['routing']} drafts={s['drafts']}")
        print(f"outputs written to {ROOT / 'outputs'}")
    else:
        export_n8n(load_workflow(DEFAULT_WF), ROOT / "workflows" / "n8n_workflow.json")
        print("wrote workflows/n8n_workflow.json")
