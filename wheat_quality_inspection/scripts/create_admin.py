"""Create or promote an admin account in the application database.

Usage (from backend/):
    .venv/Scripts/python.exe ../scripts/create_admin.py --email admin@example.com --name "Admin"
The password is read interactively (or from the WHEAT_ADMIN_PASSWORD environment variable); it is never
passed on the command line or printed.
"""
import argparse
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app import repositories as repo  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.database.session import SessionLocal  # noqa: E402
from app.models import User  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--name", default="Administrator")
    a = ap.parse_args()
    pw = os.environ.get("WHEAT_ADMIN_PASSWORD") or getpass.getpass("Password (8-72 characters): ")
    if not 8 <= len(pw.encode()) <= 72:
        sys.exit("Password must be 8-72 bytes.")
    with SessionLocal() as db:
        u = repo.get_user_by_email(db, a.email)
        if u is None:
            u = User(email=a.email.lower(), full_name=a.name, hashed_password=hash_password(pw), role="admin",
                     is_active=True)
            db.add(u)
            action = "created"
        else:
            u.role, u.is_active, u.hashed_password = "admin", True, hash_password(pw)
            action = "promoted to admin (password reset)"
        db.flush()
        repo.audit(db, "admin.bootstrap", u.id, "user", u.id, {"action": action})
        db.commit()
        print(f"{a.email}: {action}")


if __name__ == "__main__":
    main()
