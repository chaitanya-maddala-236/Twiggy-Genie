"""Create a private, integrity-checked SQLite or PostgreSQL backup."""

from __future__ import annotations

import argparse
import base64
import hashlib
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag
from sqlalchemy.engine import URL, make_url


ENCRYPTED_MAGIC = b"TGBAK001"
CHUNK_BYTES = 4 * 1024 * 1024
NONCE_PREFIX_BYTES = 8
TAG_BYTES = 16


def decode_encryption_key(value: str) -> bytes:
    try:
        normalized = value.strip()
        decoded = base64.urlsafe_b64decode(normalized + "=" * (-len(normalized) % 4))
    except (ValueError, TypeError) as error:
        raise ValueError("BACKUP_ENCRYPTION_KEY must be URL-safe base64 for 32 random bytes.") from error
    if len(decoded) != 32:
        raise ValueError("BACKUP_ENCRYPTION_KEY must decode to exactly 32 bytes.")
    return decoded


def _encrypt_file(source: Path, destination: Path, key_value: str) -> None:
    key = decode_encryption_key(key_value)
    prefix = secrets.token_bytes(NONCE_PREFIX_BYTES)
    header = ENCRYPTED_MAGIC + prefix
    cipher = AESGCM(key)
    with source.open("rb") as reader, destination.open("xb") as writer:
        writer.write(header)
        chunk_index = 0
        while chunk := reader.read(CHUNK_BYTES):
            if chunk_index >= 2**32 - 1:
                raise RuntimeError("The backup is too large for the encrypted archive format.")
            index = chunk_index.to_bytes(4, "big")
            encrypted = cipher.encrypt(prefix + index, chunk, header + index)
            writer.write(len(encrypted).to_bytes(4, "big"))
            writer.write(encrypted)
            chunk_index += 1
        final_index = chunk_index.to_bytes(4, "big")
        final_tag = cipher.encrypt(prefix + final_index, b"", header + final_index + b"FINAL")
        writer.write(b"\x00\x00\x00\x00")
        writer.write(final_tag)


def decrypt_file(source: Path, destination: Path, key_value: str) -> None:
    key = decode_encryption_key(key_value)
    cipher = AESGCM(key)
    try:
        with source.open("rb") as reader, destination.open("xb") as writer:
            header = reader.read(len(ENCRYPTED_MAGIC) + NONCE_PREFIX_BYTES)
            if len(header) != len(ENCRYPTED_MAGIC) + NONCE_PREFIX_BYTES or not header.startswith(ENCRYPTED_MAGIC):
                raise RuntimeError("The encrypted backup header is invalid.")
            prefix = header[len(ENCRYPTED_MAGIC):]
            chunk_index = 0
            while True:
                size_bytes = reader.read(4)
                if len(size_bytes) != 4:
                    raise RuntimeError("The encrypted backup is truncated.")
                size = int.from_bytes(size_bytes, "big")
                if size == 0:
                    final_index = chunk_index.to_bytes(4, "big")
                    final_tag = reader.read(TAG_BYTES)
                    if len(final_tag) != TAG_BYTES:
                        raise RuntimeError("The encrypted backup final integrity tag is missing.")
                    if reader.read(1):
                        raise RuntimeError("The encrypted backup has unexpected trailing data.")
                    try:
                        cipher.decrypt(prefix + final_index, final_tag, header + final_index + b"FINAL")
                    except InvalidTag as error:
                        raise RuntimeError("The encrypted backup final integrity tag is invalid.") from error
                    break
                if size < TAG_BYTES or size > CHUNK_BYTES + TAG_BYTES:
                    raise RuntimeError("The encrypted backup contains an invalid chunk size.")
                encrypted = reader.read(size)
                if len(encrypted) != size:
                    raise RuntimeError("The encrypted backup is truncated.")
                if chunk_index >= 2**32 - 1:
                    raise RuntimeError("The encrypted backup has too many chunks.")
                index = chunk_index.to_bytes(4, "big")
                try:
                    writer.write(cipher.decrypt(prefix + index, encrypted, header + index))
                except InvalidTag as error:
                    raise RuntimeError("The backup encryption key is wrong or the encrypted backup was altered.") from error
                chunk_index += 1
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def is_encrypted_backup(source: Path) -> bool:
    with source.open("rb") as stream:
        return stream.read(len(ENCRYPTED_MAGIC)) == ENCRYPTED_MAGIC


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sqlite_backup(database_path: Path, destination: Path) -> None:
    if not database_path.is_file():
        raise FileNotFoundError("The SQLite database file does not exist.")
    source = sqlite3.connect(database_path)
    target = sqlite3.connect(destination)
    try:
        source.backup(target)
        result = target.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise RuntimeError("The SQLite backup failed its integrity check.")
    finally:
        target.close()
        source.close()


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


def create_backup(database_url: str, destination: Path, encryption_key: str | None = None) -> str:
    parsed = make_url(database_url)
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise FileExistsError("The backup destination already exists. Choose a new unique path.")
    checksum_path = destination.with_suffix(destination.suffix + ".sha256")
    plaintext_path: Path | None = None
    try:
        output_path = destination
        if encryption_key:
            descriptor, temporary_name = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".plain", dir=destination.parent)
            os.close(descriptor)
            plaintext_path = Path(temporary_name)
            output_path = plaintext_path
            if os.name != "nt":
                plaintext_path.chmod(0o600)
        if parsed.get_backend_name() == "sqlite":
            source_name = parsed.database
            if not source_name or source_name == ":memory:":
                raise RuntimeError("A file-backed SQLite database is required for a backup.")
            source = Path(source_name)
            if not source.is_absolute():
                source = Path.cwd() / source
            if source.resolve() == output_path:
                raise ValueError("The backup path must differ from the live database path.")
            _sqlite_backup(source, output_path)
        elif parsed.get_backend_name() == "postgresql":
            _postgres_backup(parsed, output_path)
        else:
            raise RuntimeError(f"Unsupported database backend {parsed.get_backend_name()!r}.")
        if encryption_key:
            _encrypt_file(output_path, destination, encryption_key)
            output_path.unlink(missing_ok=True)
            plaintext_path = None
        if os.name != "nt":
            destination.chmod(0o600)
        digest = _sha256_file(destination)
        checksum_path.write_text(f"{digest}  {destination.name}\n", encoding="ascii")
        if os.name != "nt":
            checksum_path.chmod(0o600)
        return digest
    except Exception:
        destination.unlink(missing_ok=True)
        checksum_path.unlink(missing_ok=True)
        if plaintext_path:
            plaintext_path.unlink(missing_ok=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Backup file path. Defaults to backups/twiggy-<UTC timestamp>.dump")
    args = parser.parse_args()
    database_url = os.getenv("BACKUP_DATABASE_URL") or os.getenv("DATABASE_URL") or "sqlite:///./twiggy.db"
    encryption_key = os.getenv("BACKUP_ENCRYPTION_KEY")
    created = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = args.output or Path("backups") / f"twiggy-{created}.backup"
    try:
        digest = create_backup(database_url, output, encryption_key=encryption_key)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Backup failed: {error}", file=sys.stderr)
        return 1
    print(f"Backup created at {output.resolve()}")
    print(f"SHA-256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
