"""Password rules, password hashing and masking of personal data."""

import re

from werkzeug.security import check_password_hash, generate_password_hash

MIN_LENGTH = 8
MAX_FAILED_ATTEMPTS = 5
LOCK_MINUTES = 15


def password_problems(password, username=""):
    """Return a list of reasons the password is not allowed (empty list = OK).
    Only two rules: at least 8 characters, and at least one number."""
    problems = []
    if len(password) < MIN_LENGTH:
        problems.append(f"Use at least {MIN_LENGTH} characters.")
    if not re.search(r"\d", password):
        problems.append("Include at least one number.")
    return problems


def hash_password(password):
    return generate_password_hash(password)  # salted, slow hash (scrypt)


def verify_password(password_hash, password):
    return check_password_hash(password_hash, password)


def mask_name(name):
    """'Sok Dara' -> 'S** D***'"""
    if not name:
        return "Unknown"
    return " ".join(part[0] + "*" * (len(part) - 1) for part in name.split())


def mask_phone(phone):
    """'012345678' -> '******678'"""
    if not phone:
        return ""
    return "*" * max(len(phone) - 3, 3) + phone[-3:]
