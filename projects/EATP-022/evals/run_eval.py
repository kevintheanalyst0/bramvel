"""Runs the demo (rule-based) engine against evals/conversations.json and
reports per-turn accuracy overall and per language -- the engine this
always measures, since it is free, deterministic, and guaranteed to run
without ANTHROPIC_API_KEY. Pass --live to additionally run Claude Haiku
for comparison, and --log to write each turn to outputs/conversations.jsonl
via src/agent/transcript.py (the charter's "conversation logging for
evaluation" deliverable, exercised here as well as by the app).

Usage:
    uv run python projects/EATP-022/evals/run_eval.py
    uv run python projects/EATP-022/evals/run_eval.py --live
    uv run python projects/EATP-022/evals/run_eval.py --log
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path

_EVALS_DIR = Path(__file__).resolve().parent
_PROJECT_DIR = _EVALS_DIR.parent
_REPO_ROOT = _PROJECT_DIR.parents[1]
sys.path.insert(0, str(_REPO_ROOT))


def _load_src():
    if "eatp022_src" in sys.modules:
        return sys.modules["eatp022_src"]
    spec = importlib.util.spec_from_file_location(
        "eatp022_src",
        _PROJECT_DIR / "src" / "__init__.py",
        submodule_search_locations=[str(_PROJECT_DIR / "src")],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["eatp022_src"] = module
    spec.loader.exec_module(module)
    return module


_load_src()

from eatp022_src.agent import transcript  # noqa: E402
from eatp022_src.agent.conversation import ConversationState, orchestrate_turn  # noqa: E402

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.semantic.engine.registry import load_registry  # noqa: E402


def _matches(turn_spec: dict, parsed) -> bool:
    if parsed.status != turn_spec["expected_status"]:
        return False
    if turn_spec["expected_status"] in ("resolved", "unavailable"):
        return parsed.metric == turn_spec.get("expected_metric")
    return True


def run(engine_name: str, mode: str, con, registry, conversations: list[dict], log: bool) -> dict:
    results = []
    for conv in conversations:
        state = ConversationState(session_id=f"eval-{conv['id']}")
        for turn_spec in conv["turns"]:
            turn = orchestrate_turn(con, state, turn_spec["question"], registry, mode=mode)
            if log:
                transcript.log_turn(state.session_id, turn)
            ok = _matches(turn_spec, turn.parsed)
            results.append(
                {
                    "conversation_id": conv["id"],
                    "language": conv["language"],
                    "question": turn_spec["question"],
                    "expected_status": turn_spec["expected_status"],
                    "expected_metric": turn_spec.get("expected_metric"),
                    "actual_status": turn.parsed.status,
                    "actual_metric": turn.parsed.metric,
                    "followup": turn.followup,
                    "correct": ok,
                }
            )

    by_lang: dict[str, list[dict]] = {}
    for r in results:
        by_lang.setdefault(r["language"], []).append(r)

    summary = {
        "engine": engine_name,
        "total": len(results),
        "correct": sum(r["correct"] for r in results),
    }
    for lang, rows in sorted(by_lang.items()):
        summary[f"{lang}_total"] = len(rows)
        summary[f"{lang}_correct"] = sum(r["correct"] for r in rows)
    summary["failures"] = [r for r in results if not r["correct"]]
    return summary


def _print_summary(summary: dict) -> None:
    total, correct = summary["total"], summary["correct"]
    print(f"\n=== {summary['engine']} engine ===")
    print(f"Overall: {correct}/{total} ({correct / total:.1%})")
    for lang in ("en", "es"):
        if f"{lang}_total" in summary:
            t, c = summary[f"{lang}_total"], summary[f"{lang}_correct"]
            print(f"  {lang}: {c}/{t} ({c / t:.1%})")
    if summary["failures"]:
        print("Failures:")
        for f in summary["failures"]:
            print(
                f"  [conv {f['conversation_id']:>2} {f['language']}] {f['question']!r}\n"
                f"      expected: {f['expected_status']}"
                f"{'/' + f['expected_metric'] if f.get('expected_metric') else ''}"
                f"  actual: {f['actual_status']}/{f['actual_metric']}"
            )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Also run the Claude Haiku engine")
    parser.add_argument(
        "--log", action="store_true", help="Log every turn to outputs/conversations.jsonl"
    )
    args = parser.parse_args()

    conversations = json.loads((_EVALS_DIR / "conversations.json").read_text())
    registry = load_registry()
    con = get_duckdb_connection(read_only=True)

    demo_summary = run("demo (rule-based)", "demo", con, registry, conversations, args.log)
    _print_summary(demo_summary)

    if args.live:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print("\n--live requested but ANTHROPIC_API_KEY is not set; skipping.")
        else:
            live_summary = run(
                "live (Claude Haiku)", "live", con, registry, conversations, args.log
            )
            _print_summary(live_summary)

    con.close()


if __name__ == "__main__":
    main()
