from __future__ import annotations

import pytest

from agent import redact_vault_values


@pytest.mark.parametrize("value", [" ", "\t\n", ""])
def test_whitespace_only_vault_values_are_not_registered(value, monkeypatch):
    registry = {}
    monkeypatch.setattr(redact_vault_values, "_VAULT_REDACTION_VALUES", registry)
    monkeypatch.setattr(redact_vault_values, "vault_scope", lambda: "profile")

    redact_vault_values.register_vault_redaction_value(value)

    assert redact_vault_values.vault_values("profile") == ()
    assert redact_vault_values.redact_registered_vault_values("hello world") == "hello world"
