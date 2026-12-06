"""Deterministic limits and CSRF binding checks."""

import secrets

import pytest

from bingo_studio.web.auth_security import AttemptLimiter, AuthHttpSettings, CsrfProtection


@pytest.mark.parametrize(
    "origin",
    [
        "http://example.com",
        "http://localhost:8000/path",
        "https://host/?query=x",
        "https://user:pass@host",
        "https://host#fragment",
        "ftp://host",
        "https://",
        "https://host:99999",
        "https://host/",
    ],
)
def test_invalid_origin(origin):
    with pytest.raises(ValueError):
        AuthHttpSettings(origin, True)


def test_https_default_and_explicit_development_mode(monkeypatch):
    monkeypatch.delenv("BINGO_AUTH_ORIGIN", raising=False)
    monkeypatch.delenv("BINGO_AUTH_ALLOW_INSECURE_LOOPBACK", raising=False)
    assert AuthHttpSettings.from_environment().secure
    with pytest.raises(ValueError):
        AuthHttpSettings("http://127.0.0.1:8000")
    monkeypatch.setenv("BINGO_AUTH_ORIGIN", "http://127.0.0.1:8000")
    monkeypatch.setenv("BINGO_AUTH_ALLOW_INSECURE_LOOPBACK", "1")
    config = AuthHttpSettings.from_environment()
    assert not config.secure
    assert config.session_cookie == "bingo_dev_session"
    assert config.csrf_cookie == "bingo_dev_csrf"


def test_csrf_bound_to_session_and_nonce():
    protection = CsrfProtection()
    nonce, session, other = (secrets.token_urlsafe(32) for _ in range(3))
    signed = protection.issue(nonce, session)
    assert protection.verify(nonce, session, signed)
    assert not protection.verify(nonce, other, signed)
    assert not protection.verify(other, session, signed)
    assert not protection.verify(None, session, signed)
    assert not protection.verify("invalid", session, signed)
    assert not protection.verify(nonce, session, None)
    assert not protection.verify(nonce, session, "x" * 64)
    assert not CsrfProtection().verify(nonce, session, signed)
    anonymous = protection.issue(nonce, None)
    assert protection.verify(nonce, None, anonymous)
    assert not protection.verify(nonce, session, anonymous)


def test_subject_ip_and_window_limits():
    now = [0.0]
    limiter = AttemptLimiter(lambda: now[0])
    for i in range(5):
        assert limiter.admit(f"ip{i}", "alice")
    assert not limiter.admit("other", "alice")
    for i in range(10):
        assert limiter.admit("same-ip", f"subject{i}")
    assert not limiter.admit("same-ip", "different")
    now[0] = 59.9
    assert not limiter.admit("other", "alice")
    now[0] = 60.0
    assert limiter.admit("other", "alice")
    assert limiter.admit("same-ip", "different")


def test_global_limit_and_crypto_concurrency():
    limiter = AttemptLimiter()
    for i in range(60):
        assert limiter.admit(f"ip{i}", f"subject{i}")
    assert not limiter.admit("new", "new")
    assert limiter.crypto_slots.acquire(blocking=False)
    assert limiter.crypto_slots.acquire(blocking=False)
    assert not limiter.crypto_slots.acquire(blocking=False)
    limiter.crypto_slots.release()
    limiter.crypto_slots.release()
