# Email Triage Automation (n8n/Zapier-style workflow)

A declarative email triage pipeline for the shared inbox of **Brightloom Creative Studio**, a fictional
design agency. Every email, person, company and domain in this project is synthetic (domains use the
reserved `.example` TLD).

## Client problem

Brightloom's `hello@` inbox gets sales leads, support tickets, billing questions, partnership pitches,
job applications and spam all mixed together. Account managers were reading everything by hand, urgent
support issues waited behind newsletters, and nobody had a daily picture of what came in.

## Solution

A workflow of eight nodes defined in YAML (`workflows/triage_workflow.yaml`) and executed by a small
Python engine, the same shape as an n8n or Zapier flow:

1. **Ingest**: load the inbox (JSON here; IMAP trigger in the n8n version).
2. **Classify**: TF-IDF (word 1-2 grams + char 3-5 grams) + Logistic Regression, trained on the train split.
3. **Extract entities**: regex for invoice ids, ticket ids, amounts, dates, phones, URLs, job role.
4. **Priority score**: 0-100 transparent score (category base + urgency keywords + amount + deadline
   within 3 days + existing-client domain), bucketed P1-P4, with the reasons logged per email.
5. **Route**: category -> queue/owner, SLA hours per priority, P1 escalation channel, and a
   **human-review gate** when classifier confidence < 0.45.
6. **Draft reply**: category template filled with entities. Drafts are text files marked
   `[DRAFT - NOT SENT]`. **Nothing is ever sent.** Spam and review-gated emails get no draft.
7. **Log**: `triage_log.csv` plus a formatted `triage_sheet.xlsx` ("Sheets" export).
8. **Daily digest**: one markdown section per day (counts, top P1/P2, review queue).

All weights, thresholds, queues and SLAs live in the YAML, so ops staff can change rules without code.
The engine validates the graph (unknown node types, unknown connections, cycles) before running.

An **n8n-compatible workflow JSON sketch** (`workflows/n8n_workflow.json`, generated from the YAML)
shows how each node maps to n8n:

| Local node | n8n node | Note |
|---|---|---|
| `ingest.json` | IMAP Email trigger (`emailReadImap`) | shared inbox |
| `classify.tfidf_logreg` | HTTP Request | calls this model served as a small API |
| `extract.regex` | Code | port of `extract_entities()` |
| `priority.score` | Code | port of `priority_score()` + `bucket()` |
| `route.rules` | Switch | one output per queue + review fallback |
| `draft.template` | Code | draft only, no send node in the graph |
| `log.sheet` | Google Sheets (append) | sheet id placeholder |
| `digest.daily` | Code (run from a Schedule trigger) | daily summary |

## Architecture

```
data/emails.json (480 synthetic emails, seed 42, 70/30 stratified split)
        |
        v
 workflows/triage_workflow.yaml  --->  triage/workflow.py (engine: validate DAG, run nodes)
        |                                        |
        |    ingest -> classify -> extract -> priority -> route -> draft -> log -> digest
        |                |            |          |          |        |       |       |
        |         classifier.py   enrich.py  enrich.py  enrich.py drafts.py  CSV/XLSX  markdown
        |                                                          |
        |                                    optional ClaudeDrafter (claude-sonnet-5-5)
        v
 triage/n8n_export.py -> workflows/n8n_workflow.json
 triage/figures.py    -> outputs/workflow_diagram.png, outputs/confusion_matrix.png
```

## How to run

```bash
python3 -m pip install -r requirements.txt
python3 run_demo.py                 # generate data + run workflow + figures + n8n export
python3 -m triage generate --seed 42
python3 -m triage demo              # rerun on existing data
python3 -m triage export-n8n
python3 -m pytest -q
```

Optional Claude drafting (not needed for anything else):

```bash
python3 -m pip install anthropic
export ANTHROPIC_API_KEY=...        # or: ant auth login
python3 -m triage demo --provider claude
```

The adapter rewrites each template with `claude-sonnet-5-5` (server-side refusal fallback enabled) and
falls back to the offline template on a missing key, refusal or any API error. Output is still only a
draft file.

## Measured demo results

From `python3 run_demo.py` (seed 42; 336 train / 144 held-out test emails, 24 per category).
Files: `outputs/metrics.json`, `outputs/run_summary.json`.

| Metric (test split, n=144) | Value |
|---|---|
| Accuracy | **0.9306** |
| Macro-F1 | **0.9305** |
| Spam F1 | 1.000 |
| Weakest class F1 (partnership) | 0.889 |
| Auto-routed emails | 138, of which 96.4% landed in the correct queue |
| Sent to human review (confidence < 0.45) | 6, of which 5 were genuinely misclassified |
| High-urgency emails scored P1/P2 (recall) | 0.92 |
| Priority bucket vs. ground-truth urgency (3-way agreement) | 0.674 |
| Drafts written / no reply (spam) / skipped (review) | 114 / 24 / 6 |

Main confusions: partnership <-> job application and support <-> billing, which come from the
deliberately ambiguous "hard" emails in the generator (20% of non-spam emails are short and vague, and
30% of those borrow a neighbouring category's wording).

The priority score finds urgent mail well (0.92 recall on high urgency) but separates "medium" from
"low" poorly, because it only sees keywords, amounts, deadlines and client domain. That is the honest
weak spot of a rule-based score.

Figures: `outputs/workflow_diagram.png`, `outputs/confusion_matrix.png`.
Other outputs: `outputs/triage_log.csv`, `outputs/triage_sheet.xlsx`, `outputs/daily_digest.md`,
`outputs/drafts/*.txt`, `outputs/n8n_workflow.json`. Sample `.eml` files: `data/eml_samples/`.

## What is tested / limitations

Tested (`python3 -m pytest -q`, 16 tests): seeded and balanced data generation, stratified disjoint
split, fictional domains only, classifier accuracy/macro-F1 > 0.85 on the test split, entity extraction,
priority ordering, spam forced to 0, VIP boost, review gate and P1 escalation, graph validation
(unknown node type, cycle), full end-to-end run writing CSV/XLSX/summary, drafts always carry the
NOT SENT banner and spam/review items get none, digest totals, offline draft filling, Claude adapter
fallback without a key, and n8n JSON structure (all connections point to real nodes, no send node).

Not tested / limitations:
- The Claude adapter's live API path is not exercised in tests (no key in CI).
- The n8n JSON is a documentation sketch generated from the YAML; it was not imported into a running
  n8n instance, and its Code nodes contain placeholders rather than full JavaScript ports.
- The data is synthetic and template-based, so real inbox accuracy will be lower; retrain on the
  client's own labelled mail before relying on it.
- No IMAP/Gmail connection is made; ingest reads a local JSON file.
