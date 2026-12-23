"""Restore a backup into a disposable empty database and verify catalog rows."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL, make_url

# Running this file directly puts ``scripts/`` first on sys.path. Add the
# repository root so the shared backup codec imports consistently on Linux,
# Windows, and through the module entry point.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.db_backup import decrypt_file, is_encrypted_backup


def _verify_checksum(backup: Path) -> None:
    sidecar = backup.with_suffix(backup.suffix + ".sha256")
    if not sidecar.exists():
        return
    expected = sidecar.read_text(encoding="ascii").split()[0]
    digest = hashlib.sha256()
    with backup.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if not hmac.compare_digest(expected.lower(), digest.hexdigest()):
        raise RuntimeError("The backup checksum does not match its manifest.")


def _sqlite_restore(backup: Path, target: Path) -> tuple[int, int]:
    if target.exists():
        raise RuntimeError("The SQLite restore target already exists. Choose a new disposable path.")
    try:
        source = sqlite3.connect(backup)
        destination = sqlite3.connect(target)
        try:
            source.backup(destination)
            destination.commit()
            check = destination.execute("PRAGMA integrity_check").fetchone()
            if not check or check[0] != "ok":
                raise RuntimeError("The restored SQLite database failed its integrity check.")
            restaurants = destination.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0]
            dishes = destination.execute("SELECT COUNT(*) FROM dishes").fetchone()[0]
            if restaurants != 120 or dishes != 3000:
                raise RuntimeError(f"Unexpected restored catalog size ({restaurants} restaurants, {dishes} dishes).")
            return restaurants, dishes
        finally:
            destination.close()
            source.close()
    except Exception:
        target.unlink(missing_ok=True)
        raise


def _postgres_restore(backup: Path, database_url: URL) -> tuple[int, int]:
    if "restore" not in (database_url.database or "").lower() and "test" not in (database_url.database or "").lower():
        raise RuntimeError("For safety, the PostgreSQL target database name must include 'restore' or 'test'.")
    pg_restore = shutil.which("pg_restore")
    if not pg_restore:
        raise RuntimeError("Install PostgreSQL client tools to verify a PostgreSQL restore.")
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        if inspect(engine).get_table_names(schema="public"):
            raise RuntimeError("The PostgreSQL restore target is not empty. No tables were changed.")
        safe_url = database_url.set(drivername="postgresql", password=None).render_as_string(hide_password=False)
        env = os.environ.copy()
        if database_url.password:
            env["PGPASSWORD"] = database_url.password
        subprocess.run(
            [pg_restore, "--exit-on-error", "--no-owner", "--no-privileges", "--dbname", safe_url, str(backup)],
            check=True,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        with engine.connect() as connection:
            restaurants = connection.execute(text("SELECT COUNT(*) FROM restaurants")).scalar_one()
            dishes = connection.execute(text("SELECT COUNT(*) FROM dishes")).scalar_one()
            if restaurants != 120 or dishes != 3000:
                raise RuntimeError(f"Unexpected restored catalog size ({restaurants} restaurants, {dishes} dishes).")
        return int(restaurants), int(dishes)
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path)
    parser.add_argument("--target-url", default=os.getenv("RESTORE_DATABASE_URL"))
    parser.add_argument("--sqlite-target", type=Path, help="Disposable SQLite target path when testing a SQLite backup")
    parser.add_argument("--encryption-key", default=os.getenv("BACKUP_ENCRYPTION_KEY"), help="URL-safe base64 32-byte backup key, or BACKUP_ENCRYPTION_KEY")
    args = parser.parse_args()
    if not args.backup.is_file():
        print("Backup file does not exist.", file=sys.stderr)
        return 2
    try:
        backup = args.backup.resolve()
        _verify_checksum(backup)
        if is_encrypted_backup(backup):
            if not args.encryption_key:
                raise RuntimeError("This backup is encrypted. Set BACKUP_ENCRYPTION_KEY or pass --encryption-key.")
            with tempfile.TemporaryDirectory(prefix="twiggy-restore-") as temporary_directory:
                plaintext = Path(temporary_directory) / "decrypted.backup"
                decrypt_file(backup, plaintext, args.encryption_key)
                if args.sqlite_target:
                    counts = _sqlite_restore(plaintext, args.sqlite_target.resolve())
                elif args.target_url:
                    target_url = make_url(args.target_url)
                    if target_url.get_backend_name() != "postgresql":
                        raise RuntimeError("--target-url must point to a disposable PostgreSQL database. Use --sqlite-target for SQLite.")
                    counts = _postgres_restore(plaintext, target_url)
                else:
                    raise RuntimeError("Set RESTORE_DATABASE_URL or provide --sqlite-target for a disposable restore target.")
        elif args.sqlite_target:
            counts = _sqlite_restore(backup, args.sqlite_target.resolve())
        elif args.target_url:
            target_url = make_url(args.target_url)
            if target_url.get_backend_name() != "postgresql":
                raise RuntimeError("--target-url must point to a disposable PostgreSQL database. Use --sqlite-target for SQLite.")
            counts = _postgres_restore(backup, target_url)
        else:
            raise RuntimeError("Set RESTORE_DATABASE_URL or provide --sqlite-target for a disposable restore target.")
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, sqlite3.Error) as error:
        print(f"Restore verification failed: {error}", file=sys.stderr)
        return 1
    print(f"Restore verified with {counts[0]} restaurants and {counts[1]} dishes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
