"""Password hashing and input validation."""

from __future__ import annotations

import re

import bcrypt

SPECIAL_CHARACTERS = "!@#$%^&*()-_=+[]{};:,.?/"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9 ]{7,15}$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def check_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:  # malformed hash
        return False


def password_problems(password: str) -> list[str]:
    """Return what is missing from a password (an empty list means it is strong enough)."""
    problems = []
    if len(password) < 8:
        problems.append("at least 8 characters")
    if not any(c.isdigit() for c in password):
        problems.append("a number")
    if not any(c.isupper() for c in password):
        problems.append("an uppercase letter")
    if not any(c.islower() for c in password):
        problems.append("a lowercase letter")
    if not any(c in SPECIAL_CHARACTERS for c in password):
        problems.append("a special character")
    return problems


def valid_email(email: str) -> bool:
    return bool(EMAIL_RE.match(email.strip()))


def valid_phone(phone: str) -> bool:
    return bool(PHONE_RE.match(phone.strip()))


def valid_username(username: str) -> bool:
    return bool(USERNAME_RE.match(username.strip()))
