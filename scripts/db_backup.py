"""Create a private, integrity-checked SQLite or PostgreSQL backup."""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.engine import make_url


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sqlite_backup(database_path: Path, destination: Path) -> None:
    if not database_path.is_file():
        raise FileNotFoundError("The SQLite database file does not exist.")
    with sqlite3.connect(database_path) as source, sqlite3.connect(destination) as target:
        source.backup(target)
        result = target.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise RuntimeError("The SQLite backup failed its integrity check.")


def _postgres_backup(database_url: URL, destination: Path) -> None:
    pg_dump = shutil.which("pg_dump")
    pg_restore = shutil.which("pg_restore")
    if not pg_dump or not pg_restore:
        raise RuntimeError("Install PostgreSQL client tools to back up a PostgreSQL database.")

    password = database_url.password
    safe_url = database_url.set(drivername="postgresql", password=None).render_as_string(hide_password=False)
    env = os.environ.copy()
    if password:
        env["PGPASSWORD"] = password
    subprocess.run(
        [pg_dump, "--format=custom", "--no-owner", "--no-privileges", "--file", str(destination), "--dbname", safe_url],
        check=True,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    subprocess.run(
        [pg_restore, "--list", str(destination)],
        check=True,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )


def create_backup(database_url: str, destination: Path) -> str:
    parsed = make_url(database_url)
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        if parsed.get_backend_name() == "sqlite":
            source_name = parsed.database
            if not source_name or source_name == ":memory:":
                raise RuntimeError("A file-backed SQLite database is required for a backup.")
            source = Path(source_name)
            if not source.is_absolute():
                source = Path.cwd() / source
            if source.resolve() == destination:
                raise ValueError("The backup path must differ from the live database path.")
            _sqlite_backup(source, destination)
        elif parsed.get_backend_name() == "postgresql":
            _postgres_backup(parsed, destination)
        else:
            raise RuntimeError(f"Unsupported database backend {parsed.get_backend_name()!r}.")
        if os.name != "nt":
            destination.chmod(0o600)
        digest = _sha256_file(destination)
        checksum_path = destination.with_suffix(destination.suffix + ".sha256")
        checksum_path.write_text(f"{digest}  {destination.name}\n", encoding="ascii")
        if os.name != "nt":
            checksum_path.chmod(0o600)
        return digest
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Backup file path. Defaults to backups/twiggy-<UTC timestamp>.dump")
    args = parser.parse_args()
    database_url = os.getenv("BACKUP_DATABASE_URL") or os.getenv("DATABASE_URL") or "sqlite:///./twiggy.db"
    created = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = args.output or Path("backups") / f"twiggy-{created}.backup"
    try:
        digest = create_backup(database_url, output)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Backup failed: {error}", file=sys.stderr)
        return 1
    print(f"Backup created at {output.resolve()}")
    print(f"SHA-256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
