"""Copy the local PostgreSQL public schema and data to a fresh Supabase database."""

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse


def target_connection_environment(database_url):
    parsed = urlparse(database_url)
    if parsed.scheme not in ("postgres", "postgresql"):
        raise ValueError("SUPABASE_DATABASE_URL must be a PostgreSQL connection URI.")

    database_name = unquote(parsed.path.lstrip("/"))
    if not parsed.hostname or not parsed.username or not database_name:
        raise ValueError("SUPABASE_DATABASE_URL must include host, username, and database.")

    query = parse_qs(parsed.query)
    return {
        "PGHOST": parsed.hostname,
        "PGPORT": str(parsed.port or 5432),
        "PGUSER": unquote(parsed.username),
        "PGPASSWORD": unquote(parsed.password or ""),
        "PGDATABASE": database_name,
        "PGSSLMODE": query.get("sslmode", ["require"])[0],
        "PGCONNECT_TIMEOUT": "15",
    }


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Copy all tables and data in the local PostgreSQL public schema "
            "to a fresh Supabase database."
        )
    )
    parser.add_argument(
        "--confirm-empty-target",
        action="store_true",
        help="Confirm that the target Supabase database is fresh and has no app tables.",
    )
    args = parser.parse_args()

    if not args.confirm_empty_target:
        parser.error("Pass --confirm-empty-target only after creating a fresh Supabase project.")

    database_url = os.getenv("SUPABASE_DATABASE_URL")
    if not database_url:
        parser.error("Set SUPABASE_DATABASE_URL to the Supabase PostgreSQL connection URI.")

    missing_tools = [name for name in ("pg_dump", "pg_restore") if not shutil.which(name)]
    if missing_tools:
        parser.error(
            "PostgreSQL client tools not found on PATH: "
            + ", ".join(missing_tools)
            + ". Install the PostgreSQL command-line tools first."
        )

    source_name = os.getenv("DB_NAME")
    source_user = os.getenv("DB_USER")
    if not source_name or not source_user:
        parser.error("Set DB_NAME and DB_USER for your local PostgreSQL database.")

    source_environment = os.environ.copy()
    source_environment.update(
        {
            "PGHOST": os.getenv("DB_HOST", "localhost"),
            "PGPORT": os.getenv("DB_PORT", "5432"),
            "PGUSER": source_user,
            "PGPASSWORD": os.getenv("DB_PASSWORD", ""),
            "PGDATABASE": source_name,
            "PGCONNECT_TIMEOUT": "15",
        }
    )
    target_environment = os.environ.copy()
    target_environment.update(target_connection_environment(database_url))

    with tempfile.TemporaryDirectory(prefix="student-db-migration-") as temp_dir:
        dump_path = Path(temp_dir) / "public.dump"
        subprocess.run(
            [
                "pg_dump",
                "--no-password",
                "--format=custom",
                "--no-owner",
                "--no-acl",
                "--schema=public",
                f"--file={dump_path}",
                "--dbname",
                source_name,
            ],
            env=source_environment,
            check=True,
        )
        subprocess.run(
            [
                "pg_restore",
                "--no-password",
                "--exit-on-error",
                "--single-transaction",
                "--no-owner",
                "--no-acl",
                "--schema=public",
                "--dbname",
                target_environment["PGDATABASE"],
                str(dump_path),
            ],
            env=target_environment,
            check=True,
        )

    print("Local public schema and data copied to Supabase.")


if __name__ == "__main__":
    main()
