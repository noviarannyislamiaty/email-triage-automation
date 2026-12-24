"""Matplotlib figures: workflow diagram with run counts, and the confusion matrix."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

INK = "#1F2937"
MUTED = "#6B7280"
ACCENT = "#1F3A5F"
BG = "#F8FAFC"

NODE_LABELS = {
    "ingest": ("Ingest", "IMAP / JSON"),
    "classify": ("Classify", "TF-IDF + LogReg"),
    "extract": ("Extract", "regex entities"),
    "priority": ("Priority", "score 0-100"),
    "route": ("Route", "rules + review gate"),
    "draft": ("Draft reply", "template, never sent"),
    "log": ("Log", "CSV + Sheets"),
    "digest": ("Digest", "daily markdown"),
}


def workflow_diagram(summary: dict[str, Any], path: Path) -> None:
    """Draw the node pipeline (two rows of four) with queue counts from the run."""
    nodes = [n["id"] for n in summary["nodes"]]
    fig, ax = plt.subplots(figsize=(13, 6.4), dpi=150)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    ax.set_xlim(0, 13)
    ax.set_ylim(0, 6.4)
    ax.axis("off")
    ax.text(0.4, 6.0, "Brightloom Creative Studio (fictional) - inbox triage workflow", fontsize=17, weight="bold", color=INK)
    clf = summary.get("classification") or {}
    ax.text(0.4, 5.6, f"{summary['n_inbox']} held-out emails processed | accuracy {clf.get('accuracy', 0):.3f} | "
                      f"macro-F1 {clf.get('macro_f1', 0):.3f} | {summary['needs_review']} sent to human review",
            fontsize=10.5, color=MUTED)
    w, h = 2.4, 1.05
    pos = {}
    for i, nid in enumerate(nodes):
        row, col = divmod(i, 4)
        x = 0.5 + col * 3.15 if row == 0 else 0.5 + (3 - col) * 3.15
        y = 4.0 if row == 0 else 2.2
        pos[nid] = (x, y)
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.04,rounding_size=0.12",
                                    fc="white", ec=ACCENT, lw=1.6))
        title, sub = NODE_LABELS.get(nid, (nid, ""))
        ax.text(x + w / 2, y + 0.68, f"{i + 1}. {title}", ha="center", fontsize=11.5, weight="bold", color=INK)
        ax.text(x + w / 2, y + 0.3, sub, ha="center", fontsize=9, color=MUTED)
    for a, b in zip(nodes, nodes[1:]):
        (x1, y1), (x2, y2) = pos[a], pos[b]
        if y1 == y2:
            start = (x1 + w, y1 + h / 2) if x2 > x1 else (x1, y1 + h / 2)
            end = (x2, y2 + h / 2) if x2 > x1 else (x2 + w, y2 + h / 2)
        else:
            start, end = (x1 + w / 2, y1), (x2 + w / 2, y2 + h)
        ax.add_patch(FancyArrowPatch(start, end, arrowstyle="-|>", mutation_scale=14, color=ACCENT, lw=1.4))
    routing = sorted(summary["routing"].items(), key=lambda kv: -kv[1])
    ax.text(0.5, 1.45, "Routing result (queue: emails)", fontsize=10.5, weight="bold", color=INK)
    ax.text(0.5, 1.0, "   ".join(f"{q}: {c}" for q, c in routing), fontsize=10, color=INK)
    pc = summary["priority_counts"]
    ax.text(0.5, 0.55, "Priority: " + "   ".join(f"{k}: {v}" for k, v in pc.items())
            + f"    |  drafts written: {sum(v for k, v in (summary.get('drafts') or {}).items() if k != 'skipped' and not k.startswith('none'))}",
            fontsize=10, color=INK)
    fig.savefig(path, bbox_inches="tight", facecolor=BG)
    plt.close(fig)


def confusion_matrix_png(clf: dict[str, Any], path: Path) -> None:
    labels = clf["labels"]
    cm = clf["confusion_matrix"]
    fig, ax = plt.subplots(figsize=(7.4, 6.2), dpi=150)
    im = ax.imshow(cm, cmap="Blues")
    ax.set_xticks(range(len(labels)), labels, rotation=35, ha="right")
    ax.set_yticks(range(len(labels)), labels)
    vmax = max(max(r) for r in cm)
    for i, row in enumerate(cm):
        for j, v in enumerate(row):
            ax.text(j, i, str(v), ha="center", va="center", fontsize=11,
                    color="white" if v > vmax * 0.6 else INK)
    ax.set_xlabel("Predicted category")
    ax.set_ylabel("True category")
    ax.set_title(f"Test split confusion matrix (n={clf['n']})\naccuracy {clf['accuracy']:.3f} | "
                 f"macro-F1 {clf['macro_f1']:.3f}", fontsize=11.5, color=INK)
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
