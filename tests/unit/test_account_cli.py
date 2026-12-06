"""Password entry and CLI failure handling do not expose secrets."""

import getpass
import warnings

import pytest
from sqlalchemy.exc import SQLAlchemyError

from bingo_studio.cli import accounts


def test_hidden_prompt_preserves_password(monkeypatch):
    secret = "  test password with spaces  "
    monkeypatch.setattr(accounts.sys.stdin, "isatty", lambda: True)
    prompts = []

    def read(prompt):
        prompts.append(prompt)
        return secret

    monkeypatch.setattr(getpass, "getpass", read)
    assert accounts._prompt_password() == secret
    assert prompts == ["Password: ", "Confirm password: "]


def test_prompt_rejects_noninteractive_input(monkeypatch):
    monkeypatch.setattr(accounts.sys.stdin, "isatty", lambda: False)

    def no_read(prompt):
        pytest.fail("Must not read from redirected stdin")

    monkeypatch.setattr(getpass, "getpass", no_read)
    with pytest.raises(accounts.PasswordEntryError, match="interactive terminal"):
        accounts._prompt_password()


def test_prompt_rejects_mismatch(monkeypatch):
    monkeypatch.setattr(accounts.sys.stdin, "isatty", lambda: True)
    values = iter(["test first password", "test second password"])
    monkeypatch.setattr(getpass, "getpass", lambda _: next(values))
    with pytest.raises(accounts.PasswordEntryError, match="do not match") as exc:
        accounts._prompt_password()
    assert "test first" not in str(exc.value)


@pytest.mark.parametrize("error", [EOFError, KeyboardInterrupt, OSError])
def test_prompt_cancellation(monkeypatch, error):
    monkeypatch.setattr(accounts.sys.stdin, "isatty", lambda: True)

    def cancel(prompt):
        raise error("secret should never appear")

    monkeypatch.setattr(getpass, "getpass", cancel)
    with pytest.raises(accounts.PasswordEntryError, match="cancelled or unavailable") as exc:
        accounts._prompt_password()
    assert "secret" not in str(exc.value)


def test_prompt_never_falls_back_to_echo(monkeypatch):
    monkeypatch.setattr(accounts.sys.stdin, "isatty", lambda: True)

    def fallback(prompt):
        warnings.warn("Cannot hide input", getpass.GetPassWarning, stacklevel=2)
        pytest.fail("Must stop before reading visible password")

    monkeypatch.setattr(getpass, "getpass", fallback)
    with pytest.raises(accounts.PasswordEntryError, match="unavailable"):
        accounts._prompt_password()


def test_cli_help_and_unknown_password_flag(monkeypatch, capsys):
    def no_database(url):
        pytest.fail("Help and invalid arguments must not open the database")

    monkeypatch.setattr(accounts, "create_database_engine", no_database)
    with pytest.raises(SystemExit) as exc:
        accounts.main(["--help"])
    assert exc.value.code == 0
    assert "create" in capsys.readouterr().out
    with pytest.raises(SystemExit) as exc:
        accounts.main(["create", "alice", "--password", "do-not-echo-this"])
    assert exc.value.code == 2
    assert "do-not-echo-this" not in capsys.readouterr().err


def test_cli_database_failure_sanitized(monkeypatch, capsys):
    def fail(url):
        raise SQLAlchemyError("postgresql://private-user:private-password@localhost")

    monkeypatch.setattr(accounts, "create_database_engine", fail)
    assert accounts.main(["list"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Account operation failed" in captured.err
    assert "private-password" not in captured.err
