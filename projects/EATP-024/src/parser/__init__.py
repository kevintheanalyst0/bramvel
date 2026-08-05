"""Natural language question -> governed semantic-layer query (EATP-024).

`parse()` is the one entry point every caller (the eval runner, the app)
uses. It picks the rule-based engine (always available, no external call) or
the Claude-backed one (only when ANTHROPIC_API_KEY is configured) and always
returns a `ParsedQuery` -- resolved, ambiguous, unresolvable or unavailable,
never a guess.
"""

from .parser import ParsedQuery, parse

__all__ = ["ParsedQuery", "parse"]
