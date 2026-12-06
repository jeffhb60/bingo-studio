"""Trusted CLI validation distinguishes input from unexpected backend failures."""

import pytest

from bingo_studio.cli import accounts


@pytest.mark.parametrize("command", ["create", "reset-password", "disable", "enable"])
def test_invalid_username_has_safe_message(monkeypatch, capsys, command):
    monkeypatch.setattr(accounts, "database_url", lambda: "sqlite://")

    def no_prompt():
        pytest.fail("Invalid username must be rejected before password prompt")

    monkeypatch.setattr(accounts, "_prompt_password", no_prompt)
    assert accounts.main([command, "invalid#name"]) == 1
    result = capsys.readouterr()
    assert result.err.startswith("Invalid username.")
    assert "invalid#name" not in result.err


@pytest.mark.parametrize("command", ["create", "reset-password"])
@pytest.mark.parametrize("password", ["short#", "#" * 129, "#" * 15 + "\ud800"])
def test_password_policy_message(monkeypatch, capsys, command, password):
    monkeypatch.setattr(accounts, "database_url", lambda: "sqlite://")
    monkeypatch.setattr(accounts, "_prompt_password", lambda: password)
    assert accounts.main([command, "alice"]) == 1
    assert capsys.readouterr().err == (
        "Password must contain 15-128 characters and be valid Unicode.\n"
    )


def test_unexpected_value_error_is_sanitized(monkeypatch, capsys):
    def fail(url):
        raise ValueError("sensitive configuration details")

    monkeypatch.setattr(accounts, "create_database_engine", fail)
    assert accounts.main(["list"]) == 1
    result = capsys.readouterr()
    assert result.err.startswith("Account operation failed.")
    assert "sensitive" not in result.err
