"""Single-question translation: natural language -> metric + dimensions +
filters + period. See ../conversation.py for the multi-turn layer built on
top of this.
"""

from .types import ParsedQuery

__all__ = ["ParsedQuery"]
