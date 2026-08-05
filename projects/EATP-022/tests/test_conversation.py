"""Unit tests for src/agent/conversation.py -- the multi-turn layer this
project adds on top of the single-question translation engine. Runs
against the built dev warehouse since every turn executes a real query.
"""

from __future__ import annotations

from eatp022_src.agent.conversation import ConversationState, orchestrate_turn
from eatp022_src.agent.resolver.catalog import load_metric_registry

REGISTRY = load_metric_registry()


def test_followup_inherits_metric_and_merges_filters(con, warehouse_built):
    state = ConversationState(session_id="t1")
    first = orchestrate_turn(con, state, "What is our gross margin?", REGISTRY, mode="demo")
    assert first.parsed.status == "resolved"
    assert first.followup is False

    second = orchestrate_turn(con, state, "and in Mexico?", REGISTRY, mode="demo")
    assert second.parsed.status == "resolved"
    assert second.parsed.metric == "gross_margin_pct"
    assert second.parsed.filters == {"geography.country_code": "MX"}
    assert second.followup is True

    third = orchestrate_turn(con, state, "what about last quarter?", REGISTRY, mode="demo")
    assert third.parsed.metric == "gross_margin_pct"
    # Period changes; the earlier turn's filter is still carried forward.
    assert third.parsed.filters == {"geography.country_code": "MX"}
    assert third.parsed.period_label == "Q3 2025"
    assert third.followup is True


def test_explicit_new_metric_is_not_treated_as_a_followup(con, warehouse_built):
    state = ConversationState(session_id="t2")
    orchestrate_turn(con, state, "What is our gross margin in Mexico?", REGISTRY, mode="demo")
    second = orchestrate_turn(
        con, state, "How many active customers do we have?", REGISTRY, mode="demo"
    )
    assert second.parsed.metric == "active_customers"
    assert second.followup is False
    # A fresh, self-contained question must not inherit the previous
    # turn's filter -- "active customers" was never asked "in Mexico".
    assert second.parsed.filters == {}


def test_unrelated_unresolvable_question_does_not_inherit_context(con, warehouse_built):
    """The conservative guard: a follow-up is only inferred when the bare
    question carries a structural signal (filter/dimension/period). A
    genuinely unrelated question after a resolved turn must still refuse --
    guessing the topic is the "confident wrong number" failure mode the
    charter warns against.
    """
    state = ConversationState(session_id="t3")
    orchestrate_turn(con, state, "What is our gross margin?", REGISTRY, mode="demo")
    second = orchestrate_turn(con, state, "What's the weather like today?", REGISTRY, mode="demo")
    assert second.parsed.status == "unresolvable"
    assert second.followup is False


def test_no_prior_turn_leaves_question_unresolvable(con, warehouse_built):
    state = ConversationState(session_id="t4")
    turn = orchestrate_turn(con, state, "and by country?", REGISTRY, mode="demo")
    assert turn.parsed.status == "unresolvable"
    assert turn.followup is False


def test_ambiguous_turn_is_not_a_valid_followup_anchor(con, warehouse_built):
    """An ambiguous turn resolves no metric, so a later structural-signal
    question must not silently inherit from it -- last_resolved() only
    ever returns a turn whose status is "resolved".
    """
    state = ConversationState(session_id="t5")
    orchestrate_turn(
        con, state, "Compare inventory turnover and employee turnover", REGISTRY, mode="demo"
    )
    followup = orchestrate_turn(con, state, "and last quarter?", REGISTRY, mode="demo")
    assert followup.parsed.status == "unresolvable"


def test_conversation_state_tracks_turns_in_order(con, warehouse_built):
    state = ConversationState(session_id="t6")
    orchestrate_turn(con, state, "What is our headcount?", REGISTRY, mode="demo")
    orchestrate_turn(con, state, "and our turnover rate?", REGISTRY, mode="demo")
    assert len(state.turns) == 2
    assert state.turns[0].question == "What is our headcount?"
    assert state.last_resolved().parsed.metric == "turnover_rate_pct"
