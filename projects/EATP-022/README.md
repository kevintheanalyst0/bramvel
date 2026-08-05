# EATP-022 — Enterprise AI Business Copilot

| | |
|---|---|
| Charter | `roadmap/charters/EATP-022.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-002 (Done), EATP-003 (Done), EATP-024 (Done) |
| Blocks | EATP-023, EATP-026 |

## Objective

A conversational assistant that answers business questions by querying the
governed semantic layer, holds multi-turn context ("and in Mexico?", "what
about last quarter?"), and refuses rather than guesses when a question
falls outside the metric catalog.

## How to run

```bash
cd ~/bramvel
uv sync
# Requires the dev warehouse EATP-001 builds — see its README if not already built.

# Evaluation set (demo/rule-based engine — always available, no API key)
uv run python projects/EATP-022/evals/run_eval.py
uv run python projects/EATP-022/evals/run_eval.py --live   # also runs Claude Haiku, if ANTHROPIC_API_KEY is set
uv run python projects/EATP-022/evals/run_eval.py --log    # also writes outputs/conversations.jsonl

# Interface
uv run uvicorn app.main:app --reload --app-dir projects/EATP-022 --port 8022
# open http://localhost:8022

# Tests (this project only — see EATP-024's README "Testing" note, which
# applies here too: a bare repo-root `pytest -q` fails during collection
# for pre-existing reasons unrelated to this project)
uv run pytest projects/EATP-022 -q
```

Set `ANTHROPIC_API_KEY` to enable live mode (Claude Haiku, with full
conversation history for coreference); leave it unset and the interface
runs entirely on the deterministic multi-turn engine plus the pre-authored
scenario library — no external call, no cost.

## Architecture

```text
question (ES/EN) + conversation history
   -> src/agent/conversation.orchestrate_turn()
        - demo (rule-based, always on) or live (Claude Haiku, if
          ANTHROPIC_API_KEY set) intent parsing
        - follow-up context carry-over (see "Design decisions")
   -> src/agent/resolver          entity resolution against the metric
                                  catalog and docs/catalogs/glossary.md
   -> semantic engine (EATP-002)  bramvel_platform.semantic.engine.resolver
                                  .resolve() -- the same function every
                                  EATP-008..024 consumer calls. Never raw SQL.
   -> src/agent/answer.answer()   citation (formula + as-of date)
   -> app/                        chat thread + insights panel (resolved
                                  query, chart, citation, suggested actions)
```

## Design decisions

- **Self-contained, not a cross-project import of EATP-024.** This
  project's `src/agent/resolver/` and `src/agent/parser/` reproduce
  EATP-024's validated entity-resolution design (bilingual term dictionary,
  `difflib` fuzzy fallback, catalog-curated filter vocabulary, formulas
  parsed live from `docs/catalogs/kpi-catalog.md`) rather than importing
  `projects/EATP-024/src/` directly. Checked before building: **no project
  in this repo imports another project's `src/`** — every downstream
  dependency (e.g. EATP-019 on EATP-017, EATP-020 on EATP-008/016) consumes
  the upstream project's *materialized output* (a `mart_*` table or an
  `outputs/` file), never its Python source, and
  the project's repository map states projects are "Self-contained." EATP-024
  has no materialized output to consume in that sense — its deliverable is
  a translation *capability*, not a data table — so "depends on EATP-024"
  is read here as: build on its validated design, not its literal code.
  This does trade off a small amount of duplication (the same
  bilingual dictionary exists in both projects) for staying consistent with
  the repo's actual, universal convention; if a third AI project
  (EATP-023 or EATP-026) needs the same capability, that would be the
  signal to promote it into `bramvel_platform/` instead of duplicating a
  third time.
- **Multi-turn context: a conservative, structural-signal carry-over.**
  `conversation.py`'s `_apply_followup_context` only inherits the previous
  turn's metric when the bare follow-up question (a) names no metric of its
  own (`status: unresolvable`) **and** (b) carries a recognisable filter,
  dimension or period signal ("in Mexico", "by country", "last quarter").
  A structurally empty follow-up ("what about that?") or a genuinely
  unrelated question ("what's the weather?") is left unresolvable rather
  than guessing the topic — inheriting a metric on no evidence is exactly
  the "confident wrong number" failure mode the charter warns against. An
  ambiguous turn is never a valid carry-over anchor either
  (`ConversationState.last_resolved()` only returns `resolved` turns).
  Live mode does the equivalent resolution itself, with strictly more
  context: the full conversation history replayed as plain-text
  user/assistant pairs, letting Claude resolve looser coreference ("what
  about there instead?") the demo engine's heuristic can't reach — see
  `llm.py`.
- **New metric mid-conversation resets carry-over.** "How many active
  customers do we have?" followed independently by "What about our churn
  rate?" resolves `churn_rate_pct` fresh, with no filters inherited from
  the previous turn — a question that names its own metric is
  self-contained by definition, never merged with unrelated prior context.
  Tested explicitly: `test_explicit_new_metric_is_not_treated_as_a_followup`.
- **Two `bramvel_platform/semantic` bugs found and fixed while building
  this project** (both affect every consumer, not just this one):
  - `computed.inventory_turnover` crashed with an unhandled `KeyError` when
    asked to group by a dimension `fact_inventory_snapshot` doesn't carry
    (e.g. geography, joinable only on `fact_sales_line`) — the COGS side's
    GROUP BY columns and the inventory side's silently diverged. Now a
    clean `UnknownDimensionError`, the same refusal shape as every other
    ungoverned dimension request. Fixed in `bramvel_platform/semantic/engine/
    computed.py`, its own commit, with a regression test in
    `bramvel_platform/semantic/tests/`.
  - `resolver/catalog.py`'s `CHANNEL_VALUES` had a bare `"store"` /
    `"tienda"` entry, which is a substring of "store format" / "formato de
    tienda" — so "by store format?" silently picked up an unintended
    `sales_channel.channel_name = Store` filter alongside the intended
    dimension. Removed (kept the unambiguous "in store" / "en tienda").
    The same bug existed in EATP-024's identical file (never triggered
    there — its eval set never asked a "by store format?" question) and
    was fixed there too, in its own commit.
- **Suggested follow-ups are a real business hint, not decoration.** The
  insights panel's "Try asking" chips combine three generic, always-safe
  prompts (by country / last quarter / by store format, in the detected
  language) with one same-domain sibling metric pulled live from the
  registry — e.g. after Gross Margin %, one suggestion is Revenue. This is
  the "business context" / "suggested actions" `visualization-guide.md`
  specifies for this project, not a hardcoded list.
- **Conversation logging.** `src/agent/transcript.py` appends one JSON line
  per turn to `outputs/conversations.jsonl` (session id, question, resolved
  metric/dimensions/filters, follow-up flag) — the charter's "Conversation
  logging for evaluation" deliverable. The chat app logs every live turn;
  `evals/run_eval.py --log` logs the eval run the same way. Row values are
  deliberately not logged (only the resolved intent) — the log is for
  evaluating translation quality, not a data export.

## Evaluation results

Measured with `uv run python projects/EATP-022/evals/run_eval.py` against
the demo (rule-based) engine, the one guaranteed to run without
`ANTHROPIC_API_KEY` and reproducible by anyone:

- **27 conversations, 57 turns**, 34 English / 23 Spanish, spanning all 8
  KPI-catalog domains. Includes: 16 follow-up chains (filter-then-period,
  dimension-then-period, independent metric mid-conversation), 2
  ambiguous-then-clarified exchanges, 2 unresolvable-then-real exchanges, 2
  unavailable-then-real exchanges, and 2 single-turn repeats of EATP-024's
  documented Procurement/Logistics On-Time-Delivery-% collision.
- **Overall: 55/57 (96.5%)** — **English 33/34 (97.1%)**, **Spanish 22/23
  (95.7%)** — comparable across languages.

### Failure analysis (2 of 57)

Both are the same known limitation, once per language: "on-time delivery
rate for shipments" resolves to Procurement's `on_time_delivery_pct`
(English) or the unrelated `shipments` metric (Spanish) instead of
Logistics' `on_time_delivery_pct_logistics`. This is the documented
Procurement/Logistics naming collision from `docs/catalogs/kpi-catalog.md`'s
own contested-definitions table, inherited from EATP-024's identical
term-dictionary design — see EATP-024's README for the full analysis. Not
re-tuned here: fixing it means adding more Spanish/English phrase variants
to `terms.py`, the same lever EATP-024 documented, not a new problem this
project introduced.

One additional, non-scored limitation surfaced during eval authoring:
`language.py`'s stopword-overlap detector defaults a bare two-word noun
phrase with no Spanish stopword ("margen bruto", spoken alone as a
clarifying answer) to English. Conversation 21's second turn hits this;
the *metric resolution* is still correct (`gross_margin_pct`), only the
detected language label is wrong, so it isn't counted as a failure by the
eval's status/metric scoring — documented here for completeness, inherited
from the same heuristic EATP-024 uses.

`--live` reruns the same 57 turns through Claude Haiku, with full
conversation history, for comparison when `ANTHROPIC_API_KEY` is
configured; not run for this README since the demo engine's numbers are
what every reviewer can reproduce for free.

## Capabilities

- ES/EN question -> metric + dimensions + filters + period, with the
  resolved query, chart and citation shown before/alongside the reply.
- Multi-turn follow-ups: a bare filter/dimension/period question after a
  resolved turn inherits that turn's metric and merges its own signal on
  top (new values override, unmentioned ones carry forward).
- A question naming its own metric is always independent, never polluted
  by unrelated prior filters.
- Ambiguity -> clarifying question naming the candidates.
- Out-of-catalog term -> explicit refusal, naming the unresolved term.
- Blocked catalog metric -> refusal citing the registry's own
  `blocked_reason`.
- Every numeric answer is computed live by
  `bramvel_platform.semantic.engine.resolver.resolve()` — never generated by
  a model, in demo or live mode.
- Every answer cites the metric's formula (parsed from
  `docs/catalogs/kpi-catalog.md`) and the data's as-of date.
- Conversation transcripts logged for evaluation
  (`outputs/conversations.jsonl`).

## Limitations

Same closed-vocabulary filter scope, same `geography.country_code`
availability caveat (varies per fact table — a request the engine can't
join now returns a citable `error`, not a crash, per the fix above), and
the same demo-engine dictionary-coverage ceiling as EATP-024 — see its
README for the full list; this project inherits them by design (same
resolver architecture) rather than repeating them here. New to this
project: follow-up carry-over is deliberately conservative and will
occasionally under-trigger (leave a genuine follow-up unresolvable) rather
than over-trigger (guess a topic with no structural evidence) — the safer
failure direction given the charter's explicit warning against a confident
wrong number.

## Deliverables

| Path | What |
|---|---|
| `src/agent/` | Resolver, parser, multi-turn conversation orchestration, answer/citation building, transcript logging |
| `app/` | Chat interface: message thread + fixed insights panel (resolved query, chart, citation, suggested follow-ups) |
| `evals/` | 57-turn, 27-conversation bilingual evaluation set + runner |
| `data/scenarios.json` | 10 pre-authored example conversations for the interface's instant-answer scenario library |
| `tests/` | Unit tests (resolver, dates, conversation carry-over) + API smoke tests |

## Acceptance criteria — verified

- [x] **Every numeric answer comes from the semantic layer, never generated
      by the model** — every path executes through
      `bramvel_platform.semantic.engine.resolver.resolve()`.
- [x] **The assistant refuses questions outside the catalog rather than
      approximating** — `test_off_catalog_question_is_unresolvable`,
      `test_unrelated_unresolvable_question_does_not_inherit_context`.
- [x] **Every answer states the metric definition used and the data
      as-of date** — `answer.py`'s `AnswerResult.formula`/`as_of_date`,
      rendered in both the chat bubble and the insights panel.
- [x] **An evaluation set of at least 50 questions is passed with a stated
      accuracy** — 57 turns, 96.5% overall (see Evaluation results).
- [x] **No prompt causes direct SQL execution against `raw` or `stg`** — no
      module in this project imports those schemas; every query goes
      through the semantic engine against `core`.
- [x] **Funciona completamente sin ANTHROPIC_API_KEY, sirviendo del
      scenario library, con el modo demo indicado claramente en la
      interfaz** — `/api/meta`'s `mode` field and the header's "Demo
      mode"/"Live" pill; no code path imports `anthropic` unless
      `ANTHROPIC_API_KEY` is set.
- [x] **Si se configura ANTHROPIC_API_KEY, responde en vivo usando el
      modelo mas pequeño que resuelva bien la tarea** — `src/agent/llm.py`
      uses `claude-haiku-4-5`, per `docs/governance/stack.md`.

## Nothing else changed permanently

No new metric, dimension, fact table, business term or architectural
decision was introduced by this project's own scope. Two pre-existing bugs
in shared code were fixed as part of building it (see "Design decisions"
above): `bramvel_platform/semantic/engine/computed.py` (EATP-002) and
`projects/EATP-024/src/resolver/catalog.py` (EATP-024) — each its own
commit, each with a regression test.
