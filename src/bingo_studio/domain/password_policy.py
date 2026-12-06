"""Password input bounds, independent of the cryptographic implementation."""

MIN_NEW_PASSWORD_LENGTH = 15
MAX_PASSWORD_LENGTH = 128
MAX_PASSWORD_BYTES = 512


def encode_candidate(password: str) -> bytes:
    """Bound verification input without imposing the new-account minimum length."""
    if not isinstance(password, str) or not 1 <= len(password) <= MAX_PASSWORD_LENGTH:
        raise ValueError("Invalid password length.")
    try:
        encoded = password.encode("utf-8")
    except UnicodeError:
        raise ValueError("Password must be valid Unicode.") from None
    # Valid UTF-8 uses at most four bytes per code point, so the character
    # bound also enforces MAX_PASSWORD_BYTES without an unreachable check.
    return encoded


def validate_new_password(password: str) -> bytes:
    """Preserve exact characters, including spaces, and reject invalid input."""
    encoded = encode_candidate(password)
    if len(password) < MIN_NEW_PASSWORD_LENGTH:
        raise ValueError("New passwords must contain at least 15 characters.")
    return encoded
