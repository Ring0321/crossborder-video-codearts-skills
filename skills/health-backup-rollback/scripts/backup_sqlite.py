"""Create and integrity-check a fresh SQLite snapshot using its online backup API."""
import argparse
from contextlib import closing
import hashlib
import json
import os
import sqlite3
import tempfile
from pathlib import Path


def backup(source, destination):
    source, destination = source.resolve(), destination.resolve()
    if not source.is_file() or destination.exists() or source == destination:
        raise ValueError("existing source and new separate destination required")
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=".sqlite-backup-", dir=destination.parent)
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=15)) as original:
            with closing(sqlite3.connect(temporary, timeout=15)) as snapshot:
                original.backup(snapshot)
                integrity = [row[0] for row in snapshot.execute("PRAGMA integrity_check")]
                if integrity != ["ok"]:
                    raise ValueError("backup integrity check failed")
        with temporary.open("rb") as stream:
            sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
        size = temporary.stat().st_size
        # Link a completed snapshot into place without overwriting an existing backup.
        os.link(temporary, destination)
        return {"integrity_check": "ok", "bytes": size, "sha256": sha256, "backup": str(destination)}
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(backup(args.source, args.destination), ensure_ascii=False, indent=2))
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()

