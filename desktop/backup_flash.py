"""Read-only ESP32-S3 backup with per-block verification, using esptool 4.12."""
from pathlib import Path
import argparse
import hashlib
import os
import esptool
from serial.tools.list_ports import comports


def backup(folder, port, size, label, expected_mac):
    candidates = [p for p in comports() if (p.vid, p.pid) == (0x303a, 0x1001)]
    if len(candidates) != 1 or candidates[0].device != port:
        raise RuntimeError("Ambiguous port")
    serial = candidates[0].serial_number.replace(":", "").lower()
    if serial != expected_mac.replace(":", "").lower():
        raise RuntimeError("Unexpected device")
    chip = esptool.detect_chip(port, connect_mode="no_reset", connect_attempts=2)
    try:
        if chip.CHIP_NAME != "ESP32-S3" or bytes(chip.read_mac()).hex() != serial:
            raise RuntimeError("Unexpected chip or serial")
        stub = chip.run_stub()
        stub._port.write_timeout = 3
        if stub.flash_id() >> 16 != 0x18 or size != 16 * 1024 * 1024:
            raise RuntimeError("Flash capacity mismatch")
        target = folder / (label + ".bin")
        partial = target.with_suffix(".partial")
        if target.exists():
            raise FileExistsError(target)
        block = 256 * 1024
        with partial.open("ab+") as out:
            offset = out.tell()
            if offset % block or offset > size:
                raise ValueError("Invalid partial image")
            for pos in range(0, size, block):
                if pos < offset:
                    out.seek(pos)
                    data = out.read(block)
                else:
                    data = stub.read_flash(pos, block)
                if len(data) != block or hashlib.md5(data).hexdigest() != stub.flash_md5sum(pos, block).lower():
                    raise ValueError(f"Block mismatch at {pos:#x}")
                if pos >= offset:
                    out.write(data)
                    out.flush()
                if (pos + block) % 1048576 == 0:
                    print(label, (pos + block) // 1048576, "MiB verified", flush=True)
            os.fsync(out.fileno())
        partial.rename(target)
    finally:
        chip._port.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("port")
    parser.add_argument("--expected-mac", required=True, help="Full MAC confirmed by the operator; never commit it")
    args = parser.parse_args()
    for name in ("original-a", "original-b"):
        if not (args.folder / (name + ".bin")).exists():
            backup(args.folder, args.port, 16 * 1024 * 1024, name, args.expected_mac)
