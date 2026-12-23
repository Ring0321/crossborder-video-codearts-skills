"""Compare a clean source directory with the exact file set and hashes in a ZIP."""
import argparse
import hashlib
import json
import stat
import zipfile
from pathlib import Path, PurePosixPath


def digest(stream):
    return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(source, package, prefix=""):
    source = source.resolve()
    if not source.is_dir():
        raise ValueError("source must be a clean staging directory")
    prefix = prefix.rstrip("/") + "/" if prefix else ""
    expected = {}
    for path in sorted(source.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"symlink in source: {path.relative_to(source)}")
        if path.is_file():
            with path.open("rb") as stream:
                expected[path.relative_to(source).as_posix()] = digest(stream)
    observed = {}
    with zipfile.ZipFile(package) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = info.orig_filename
            if not name.startswith(prefix):
                raise ValueError(f"member outside expected prefix: {name}")
            relative = name[len(prefix):]
            parts = relative.split("/")
            if not relative or "\\" in relative or any(p in {".", "..", ""} for p in parts):
                raise ValueError(f"unsafe member: {name}")
            if PurePosixPath(relative).is_absolute() or relative in observed:
                raise ValueError(f"absolute or duplicate member: {name}")
            if stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG):
                raise ValueError(f"non-regular member: {name}")
            with archive.open(info) as stream:
                observed[relative] = digest(stream)
    missing = sorted(expected.keys() - observed.keys())
    extra = sorted(observed.keys() - expected.keys())
    changed = sorted(name for name in expected.keys() & observed.keys() if expected[name] != observed[name])
    with package.open("rb") as stream:
        package_hash = digest(stream)
    return {"identical": not (missing or extra or changed), "source_files": len(expected),
            "archive_files": len(observed), "missing": missing, "extra": extra, "changed": changed,
            "package_sha256": package_hash}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("package", type=Path)
    parser.add_argument("--prefix", default="")
    args = parser.parse_args()
    try:
        result = verify(args.source, args.package, args.prefix)
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["identical"] else 2


if __name__ == "__main__":
    raise SystemExit(main())

