"""Unit tests for the explicit Journey state machine."""

from __future__ import annotations

import pytest
from src.domain.journey_state_machine import (
    is_active_guarded_state,
    is_terminal_state,
    resolve_transition,
)
from src.shared.errors import ConflictError


def test_valid_transitions_succeed() -> None:
    assert resolve_transition("DRAFT", "start") == "ACTIVE"
    assert resolve_transition("DRAFT", "cancel") == "CANCELLED"
    assert resolve_transition("ACTIVE", "safe_arrival") == "SAFE"
    assert resolve_transition("ACTIVE", "deadline_missed") == "OVERDUE"
    assert resolve_transition("OVERDUE", "checkin_confirmed") == "ACTIVE"
    assert resolve_transition("OVERDUE", "escalate") == "ESCALATING"
    assert resolve_transition("ESCALATING", "safe_arrival") == "SAFE"
    assert resolve_transition("ESCALATING", "cancel") == "CANCELLED"


def test_terminal_states_reject_further_transitions() -> None:
    for terminal in ("SAFE", "CANCELLED", "EXPIRED"):
        assert is_terminal_state(terminal) is True
        for action in ("start", "safe_arrival", "cancel", "sos", "checkin_confirmed"):
            with pytest.raises(ConflictError) as exc_info:
                resolve_transition(terminal, action)
            assert exc_info.value.code == "INVALID_STATE_TRANSITION"


def test_invalid_transitions_rejected_cleanly() -> None:
    with pytest.raises(ConflictError) as exc_info:
        resolve_transition("DRAFT", "safe_arrival")
    assert exc_info.value.code == "INVALID_STATE_TRANSITION"

    assert is_active_guarded_state("ACTIVE") is True
    assert is_active_guarded_state("DRAFT") is False
    assert is_active_guarded_state("SAFE") is False
