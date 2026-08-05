"""Conversation logging for evaluation -- the charter's "Conversation
logging for evaluation" deliverable. Appends one JSON line per turn to
`outputs/conversations.jsonl`, gitignored per methodology.md
("outputs/ Generated artefacts (gitignored unless small and final)").

Named `transcript.py`, not `logging.py` -- this package is imported with
plain `import logging` elsewhere for the stdlib module, and a same-package
`logging.py` is a needless footgun even though absolute-import semantics
would resolve it correctly.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .conversation import ConversationTurn

OUTPUTS_DIR = Path(__file__).resolve().parents[2] / "outputs"
LOG_PATH = OUTPUTS_DIR / "conversations.jsonl"


def log_turn(session_id: str, turn: ConversationTurn) -> None:
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    record = {
        "session_id": session_id,
        "timestamp": turn.timestamp,
        "question": turn.question,
        "followup": turn.followup,
        "status": turn.result.status,
        "metric": turn.parsed.metric,
        "dimensions": turn.parsed.dimensions,
        "filters": turn.parsed.filters,
        "period_label": turn.result.period_label,
        "mode": turn.parsed.mode,
        "language": turn.parsed.language,
    }
    with LOG_PATH.open("a") as f:
        f.write(json.dumps(record) + "\n")
