"""Create the first ADMIN account. The admin types their own password; it is not shown.

Run from the project folder, with the .venv active:
    python app\\create_admin.py
"""

import getpass
import re
import sys

from app import connect
from security import hash_password, password_problems


def main():
    username = input("Admin username (3-40 letters, digits, _ or .): ").strip().lower()
    if not re.fullmatch(r"[a-z0-9_.]{3,40}", username):
        sys.exit("Invalid username.")
    full_name = input("Full name: ").strip() or username
    phone = input("Phone: ").strip()
    password = getpass.getpass("Choose a password (hidden): ")
    problems = password_problems(password, username)
    if problems:
        sys.exit("Password not allowed: " + " ".join(problems))
    if getpass.getpass("Type it again: ") != password:
        sys.exit("The two passwords are different.")

    con = connect()
    try:
        if con.run("SELECT 1 FROM app_users WHERE username = :u", u=username):
            sys.exit("That username already exists.")
        con.run(
            "INSERT INTO app_users(username, full_name, phone, password_hash, requested_role, role, status, approved_at) "
            "VALUES (:u, :n, :p, :h, 'ADMIN', 'ADMIN', 'ACTIVE', NOW())",
            u=username,
            n=full_name,
            p=phone,
            h=hash_password(password),
        )
        con.run(
            "INSERT INTO auth_audit(username, event_type, detail) VALUES (:u, 'ADMIN_CREATED', 'create_admin.py')",
            u=username,
        )
        print(f"Admin '{username}' created. Sign in at http://localhost:5000/login")
    finally:
        con.close()


if __name__ == "__main__":
    main()
