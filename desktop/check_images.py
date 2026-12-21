"""Read-only structural checks for the backed-up S3 boot and application slots."""
import binascii
import io
import json
import re
import struct
import sys
from pathlib import Path
from esptool.bin_image import ESP32S3FirmwareImage


def inspect_image(data, label):
    if data == b"\xff" * len(data):
        if label == "bootloader":
            raise ValueError("Missing bootloader")
        return {"slot": label, "empty": True}
    image = ESP32S3FirmwareImage(io.BytesIO(data))
    if image.checksum != image.calculate_checksum():
        raise ValueError(f"Bad checksum in {label}")
    if not image.append_digest or image.calc_digest != image.stored_digest:
        raise ValueError(f"Missing or invalid SHA256 in {label}")
    version = data[48:80].split(b"\0")[0]
    return {"slot": label, "sha256_verified": True,
            "version": version.decode() if re.fullmatch(rb"[a-zA-Z0-9._-]+", version) else None}


def check(path):
    manifest = json.loads(path.with_suffix(".manifest.json").read_text())
    data = path.read_bytes()
    import hashlib
    if hashlib.sha256(data).hexdigest() != manifest["sha256"]:
        raise ValueError("Image differs from manifest")
    images = [inspect_image(data[:manifest["table_offset"]], "bootloader")]
    ota = []
    for p in manifest["partitions"]:
        part = data[p["offset"]:p["offset"] + p["size"]]
        if p["type"] == 0:
            images.append(inspect_image(part, p["name"]))
        if p["name"] == "otadata":
            for offset in (0, 4096):
                seq, state, crc = struct.unpack_from("<I20xII", part, offset)
                if seq != 0xffffffff and binascii.crc32(part[offset:offset+4], 0xffffffff) == crc:
                    ota.append({"sequence": seq, "state": state})
    return {"images": images, "ota_records": ota}


if __name__ == "__main__":
    path = Path(sys.argv[1])
    checks = check(path)
    print(checks)
    with path.with_suffix(".images.json").open("x") as out:
        json.dump(checks, out, indent=2)
