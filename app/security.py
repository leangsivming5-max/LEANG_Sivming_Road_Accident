"""Password rules, password hashing and masking of personal data."""

import re

from werkzeug.security import check_password_hash, generate_password_hash

MIN_LENGTH = 8
MAX_LENGTH = 128
MAX_FAILED_ATTEMPTS = 5
LOCK_MINUTES = 15

# Passwords people choose most often. A real system would also check a list of leaked passwords.
COMMON_PASSWORDS = {
    "password", "password1", "password12", "password123", "passw0rd", "12345678", "123456789",
    "1234567890", "11111111", "00000000", "qwerty123", "qwertyuiop", "abc12345", "abcd1234",
    "iloveyou1", "admin123", "welcome1", "letmein1", "11223344", "87654321", "asdf1234",
    "cambodia1", "cambodia123", "phnompenh1", "khmer123", "road2026", "accident1",
}


def password_problems(password, username=""):
    """Return a list of reasons the password is not allowed (empty list = OK)."""
    problems = []
    if len(password) < MIN_LENGTH:
        problems.append(f"Use at least {MIN_LENGTH} characters.")
    if len(password) > MAX_LENGTH:
        problems.append(f"Use at most {MAX_LENGTH} characters.")
    if not re.search(r"\d", password):
        problems.append("Include at least one number.")
    if password.lower() in COMMON_PASSWORDS:
        problems.append("This password is too common. Choose another one.")
    if username and username.lower() in password.lower():
        problems.append("Do not put your username in your password.")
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
