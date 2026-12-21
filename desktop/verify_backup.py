"""Offline verification only. Run with the project's ESP-IDF Python."""
import argparse
import hashlib
import json
from pathlib import Path
import sys


def verify(first, second, size, offset, partitions):
    if first.samefile(second):
        raise ValueError("Two independent reads are required")
    if first.stat().st_size != size or second.stat().st_size != size:
        raise ValueError("Unexpected flash size")
    with first.open("rb") as a, second.open("rb") as b:
        digest = hashlib.file_digest(a, "sha256").hexdigest()
        if digest != hashlib.file_digest(b, "sha256").hexdigest():
            raise ValueError("Flash reads differ")
        a.seek(offset)
        raw = a.read(0xc00)
        table = partitions.PartitionTable.from_binary(raw)
        table.verify()
        if not any(p.type == 0 for p in table):
            raise ValueError("No application partition")
        entries = []
        for p in sorted(table, key=lambda part: part.offset):
            if p.offset < offset + 4096 or p.size <= 0 or p.offset + p.size > size:
                raise ValueError("Partition outside flash")
            a.seek(p.offset)
            data = a.read(p.size)
            entries.append(dict(name=p.name, type=p.type, subtype=p.subtype,
                                offset=p.offset, size=p.size,
                                sha256=hashlib.sha256(data).hexdigest(),
                                app_header=p.type == 0 and data[:1] == b"\xe9"))
        if not any(e["app_header"] for e in entries):
            raise ValueError("No readable application image, check security state")
    return dict(bytes=size, sha256=digest, table_offset=offset, partitions=entries,
                restore_tested=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("idf", type=Path)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("size", type=lambda n: int(n, 0))
    parser.add_argument("offset", type=lambda n: int(n, 0))
    args = parser.parse_args()
    sys.path.insert(0, str(args.idf / "components/partition_table"))
    import gen_esp32part
    result = verify(args.first, args.second, args.size, args.offset, gen_esp32part)
    with args.first.with_suffix(".manifest.json").open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2)
    print("Matched both reads, checked partition boundaries. Restore not tested.")
