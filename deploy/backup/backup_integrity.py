"""Autentica o arquivo cifrado junto do nome, que inclui a data do backup."""

import hashlib
import hmac
import os
import sys
from pathlib import Path

HEADER = b"AUTOMATA-BACKUP-1\0"
SALT_BYTES = 32
TAG_BYTES = hashlib.sha256().digest_size
BLOCK_BYTES = 1024 * 1024


def authenticate(mode: str, name: str, source: Path, destination: Path) -> None:
    with source.open("rb") as data, destination.open("wb") as output:
        if mode == "seal":
            salt = os.urandom(SALT_BYTES)
            size = source.stat().st_size
            output.write(HEADER + salt)
        else:
            if data.read(len(HEADER)) != HEADER:
                raise ValueError("formato sem autenticação")
            salt = data.read(SALT_BYTES)
            size = source.stat().st_size - len(HEADER) - SALT_BYTES - TAG_BYTES
            if size <= 0:
                raise ValueError("arquivo incompleto")
        key = hashlib.pbkdf2_hmac(
            "sha256", os.environ["BACKUP_PASSPHRASE"].encode(), HEADER + salt, 300_000
        )
        mac = hmac.new(key, HEADER + name.encode() + b"\0" + salt, hashlib.sha256)
        while size:
            block = data.read(min(size, BLOCK_BYTES))
            if not block:
                raise ValueError("arquivo incompleto")
            mac.update(block)
            output.write(block)
            size -= len(block)
        if mode == "seal":
            output.write(mac.digest())
        elif not hmac.compare_digest(data.read(TAG_BYTES), mac.digest()):
            raise ValueError("autenticação falhou")


def main() -> None:
    mode, name, source, destination = sys.argv[1:]
    if mode not in {"seal", "open"}:
        raise SystemExit(2)
    try:
        authenticate(mode, name, Path(source), Path(destination))
    except (OSError, ValueError, KeyError):
        Path(destination).unlink(missing_ok=True)
        raise SystemExit(
            "Backup sem integridade autenticada, arquivo alterado ou frase incorreta."
        ) from None


if __name__ == "__main__":
    main()
