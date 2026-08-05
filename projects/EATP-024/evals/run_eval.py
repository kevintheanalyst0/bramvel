"""Runs the rule-based (demo) parser against evals/questions.json and reports
accuracy overall and per language -- the engine this always measures, since
it is free, deterministic, and the one guaranteed to run without
ANTHROPIC_API_KEY. Pass --live to additionally run the same set through the
Claude Haiku engine when a key is configured, for comparison.

Usage:
    uv run python projects/EATP-024/evals/run_eval.py
    uv run python projects/EATP-024/evals/run_eval.py --live
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

_EVALS_DIR = Path(__file__).resolve().parent
_PROJECT_DIR = _EVALS_DIR.parent
_REPO_ROOT = _PROJECT_DIR.parents[1]
sys.path.insert(0, str(_REPO_ROOT))


def _load_src():
    if "eatp024_src" in sys.modules:
        return sys.modules["eatp024_src"]
    spec = importlib.util.spec_from_file_location(
        "eatp024_src",
        _PROJECT_DIR / "src" / "__init__.py",
        submodule_search_locations=[str(_PROJECT_DIR / "src")],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["eatp024_src"] = module
    spec.loader.exec_module(module)
    return module


_load_src()

from eatp024_src.parser.rule_based import parse_rule_based  # noqa: E402
from eatp024_src.resolver.catalog import load_metric_registry  # noqa: E402


def _matches(question: dict, parsed) -> bool:
    if parsed.status != question["expected_status"]:
        return False
    if question["expected_status"] in ("resolved", "unavailable"):
        return parsed.metric == question.get("expected_metric")
    return True


def run(engine_name: str, parse_fn, registry, questions: list[dict]) -> dict:
    results = []
    for q in questions:
        parsed = parse_fn(q["question"], registry)
        ok = _matches(q, parsed)
        results.append(
            {**q, "actual_status": parsed.status, "actual_metric": parsed.metric, "correct": ok}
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
                f"  [{f['id']:>2} {f['language']}] {f['question']!r}\n"
                f"      expected: {f['expected_status']}"
                f"{'/' + f['expected_metric'] if f.get('expected_metric') else ''}"
                f"  actual: {f['actual_status']}/{f['actual_metric']}"
            )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Also run the Claude Haiku engine")
    args = parser.parse_args()

    questions = json.loads((_EVALS_DIR / "questions.json").read_text())
    registry = load_metric_registry()

    demo_summary = run("demo (rule-based)", parse_rule_based, registry, questions)
    _print_summary(demo_summary)

    if args.live:
        import os

        from eatp024_src.parser.llm import parse_live

        if not os.environ.get("ANTHROPIC_API_KEY"):
            print("\n--live requested but ANTHROPIC_API_KEY is not set; skipping.")
        else:
            live_summary = run("live (Claude Haiku)", parse_live, registry, questions)
            _print_summary(live_summary)


if __name__ == "__main__":
    main()
