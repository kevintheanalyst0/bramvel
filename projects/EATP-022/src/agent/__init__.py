"""EATP-022 — Enterprise AI Business Copilot. See ../../README.md.

`resolver/` and `parser/` are a self-contained adaptation of EATP-024's
entity-resolution and single-question translation engine -- this repo has
no precedent anywhere for one `projects/EATP-0XX/` importing another's
source directly (every downstream-dependent project instead only imports
`bramvel_platform/` and its own local code), so EATP-024's validated design
is reproduced here rather than imported across the project boundary. See
README.md "Design decisions" for the full reasoning.

`conversation.py` is what's actually new in this project: multi-turn
context (a follow-up question inherits the prior turn's metric when it
doesn't name one of its own), conversation-level orchestration, and
transcript logging.
"""
