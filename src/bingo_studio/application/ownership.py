"""Authentication boundary error for private operations."""


class AuthenticationRequired(Exception):
    """A valid, enabled and unexpired login session is required."""
