"""
Create the hospital admin account (or turn an existing account into an admin).

Admins can't sign up through the website; run this once per database:

    python create_admin.py                              # database in DATABASE_URL (.env)
    python create_admin.py --env-var NEON_DATABASE_URL  # another URL kept in .env, e.g. production

It asks for the name, email and password (the password is not shown while typing).
"""
import argparse
import getpass
import os
import sys

from dotenv import dotenv_values, load_dotenv


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--env-var",
        default="DATABASE_URL",
        help="name of the .env variable that holds the database URL (default: DATABASE_URL)",
    )
    args = parser.parse_args()

    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    url = os.getenv(args.env_var) or dotenv_values(".env").get(args.env_var)
    if not url:
        print(f"{args.env_var} is not set (in the environment or backend/.env).")
        return 1
    os.environ["DATABASE_URL"] = url.strip().strip("'\"")
    load_dotenv(".env")  # other settings; does not override DATABASE_URL set above

    # Imported after DATABASE_URL is set, because database.py reads it on import.
    from sqlalchemy import func

    import models
    from auth_utils import get_password_hash
    from database import engine, find_one, insert_row, update_rows, users, utcnow
    from db_migrations import migrate
    from schemas import _check_password_strength

    migrate()
    with engine.connect() as probe:
        db_name = probe.exec_driver_sql("select current_database()").scalar_one()
    print(f"Database: {db_name} ({args.env_var})")

    email = input("Admin email: ").strip()
    if "@" not in email:
        print("That doesn't look like an email address.")
        return 1

    with engine.begin() as db:
        existing = find_one(db, users, func.lower(users.c.email) == email.lower())
        if existing:
            print(f"An account already exists for {existing['email']} (role: {existing['role']}).")
            if input("Make this account an admin? It keeps its current password. [y/N] ").strip().lower() != "y":
                print("Nothing changed.")
                return 0
            update_rows(
                db,
                users,
                {"role": models.UserRoleEnum.ADMIN, "account_status": models.AccountStatusEnum.ACTIVE},
                users.c.id == existing["id"],
            )
            print(f"Done: {existing['email']} is now an admin.")
            return 0

        name = input("Full name: ").strip()
        if len(name) < 2:
            print("Please enter a name (at least 2 characters).")
            return 1
        password = getpass.getpass("Password (hidden): ")
        try:
            _check_password_strength(password)
        except ValueError as exc:
            print(exc)
            return 1
        if not 8 <= len(password) <= 72:
            print("Password must be 8 to 72 characters long.")
            return 1
        if getpass.getpass("Repeat password: ") != password:
            print("Passwords don't match.")
            return 1

        insert_row(
            db,
            users,
            {
                "name": " ".join(name.split()),
                "email": email,
                "password": get_password_hash(password),
                "role": models.UserRoleEnum.ADMIN,
                "is_available": True,
                "account_status": models.AccountStatusEnum.ACTIVE,
                "created_at": utcnow(),
            },
        )
    print(f"Admin account created for {email}. Log in on the website to open the admin dashboard.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
