"""Inspect ZIP member names, kinds, limits, and actual contents without extracting."""
import argparse
import json
import stat
import unicodedata
import zipfile
from pathlib import Path


WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                    *(f"LPT{i}" for i in range(1, 10))}


def normalized_member(info):
    name = info.orig_filename
    if not name or name.startswith("/") or any(character in name for character in '\\\x00:<>"|?*'):
        raise ValueError(f"unsafe member name: {name!r}")
    trimmed = name[:-1] if info.is_dir() else name
    parts = trimmed.split("/")
    if any(not part or part in {".", ".."} or part.endswith((".", " ")) or
           part.split(".", 1)[0].upper() in WINDOWS_RESERVED or
           any(ord(c) < 32 for c in part) for part in parts):
        raise ValueError(f"unsafe member path: {name!r}")
    return unicodedata.normalize("NFC", trimmed).casefold()


def inspect(path, *, max_total=80 * 1024 * 1024, max_file=64 * 1024 * 1024, max_members=200):
    if min(max_total, max_file, max_members) <= 0:
        raise ValueError("positive archive limits required")
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if len(members) > max_members:
            raise ValueError("too many archive members")
        paths = {}
        total = 0
        for info in members:
            path_key = normalized_member(info)
            if path_key in paths:
                raise ValueError("duplicate normalized archive path")
            paths[path_key] = info.is_dir()
            mode = stat.S_IFMT(info.external_attr >> 16)
            permitted = (0, stat.S_IFDIR) if info.is_dir() else (0, stat.S_IFREG)
            if mode not in permitted or info.flag_bits & 1:
                raise ValueError("encrypted or non-regular archive member")
            if info.is_dir() and info.file_size != 0:
                raise ValueError("directory contains data")
            if info.file_size > max_file:
                raise ValueError("archive member size exceeds limit")
            total += info.file_size
            if total > max_total:
                raise ValueError("declared archive total exceeds limit")
        for path_key in paths:
            parts = path_key.split("/")
            for index in range(1, len(parts)):
                parent = "/".join(parts[:index])
                if paths.get(parent) is False:
                    raise ValueError("file used as a parent directory")
        actual_total = 0
        for info in members:
            if info.is_dir():
                continue
            size = 0
            with archive.open(info) as stream:
                while chunk := stream.read(1024 * 1024):
                    size += len(chunk)
                    actual_total += len(chunk)
                    if size > max_file or actual_total > max_total:
                        raise ValueError("expanded archive size exceeds limit")
            if size != info.file_size:
                raise ValueError("archive member size differs from record")
        return {"files": sum(not d for d in paths.values()), "uncompressed_bytes": actual_total,
                "members": len(members), "validated": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    parser.add_argument("--max-total-mib", type=int, default=80)
    parser.add_argument("--max-file-mib", type=int, default=64)
    parser.add_argument("--max-members", type=int, default=200)
    args = parser.parse_args()
    try:
        result = inspect(args.zip, max_total=args.max_total_mib * 1024 * 1024,
                         max_file=args.max_file_mib * 1024 * 1024, max_members=args.max_members)
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, NotImplementedError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

