#!/usr/bin/env python3
"""Package the two AroundForty XIAO application images for Adafruit BLE DFU."""

import argparse
from pathlib import Path
import struct
import subprocess
import tempfile
import zipfile


FIRMWARE = Path(__file__).resolve().parents[1] / "build/firmware"
OUTPUT = FIRMWARE / "ble-dfu"
# XIAO nRF52840 with S140 7.2.0 or 7.3.0. Storage starts at 0xec000.
SD_REQUIREMENTS = "0x0100,0x0123"
APP_START = 0x27000
APP_END = 0xEC000


def application_from_uf2(path: Path) -> bytes:
    """Accept only contiguous 256-byte payloads from the Zephyr nRF52840 build."""
    data = path.read_bytes()
    count, remainder = divmod(len(data), 512)
    if remainder or not count or APP_START + count * 256 > APP_END:
        raise ValueError(f"{path}: invalid UF2 size")

    image = bytearray()
    for index in range(count):
        offset = index * 512
        # UF2 magic, family flag, target address, size, index, count, family ID.
        expected = (0x0A324655, 0x9E5D5157, 0x2000, APP_START + len(image),
                    256, index, count, 0xADA52840)
        header = struct.unpack_from("<8I", data, offset)
        trailer = struct.unpack_from("<I", data, offset + 508)[0]
        if header != expected or trailer != 0x0AB16F30:
            raise ValueError(f"{path}: unexpected UF2 block {index}")
        image.extend(data[offset + 32:offset + 288])
    return bytes(image)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, help="Extracted ZMK firmware artifact directory")
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUTPUT) as tmp:
        staging = Path(tmp)
        for side in ("L", "R"):
            name = f"AroundForty-RB_{side}"
            if args.artifacts:
                uf2 = args.artifacts / f"{name} rgbled_adapter-seeeduino_xiao_ble-zmk.uf2"
            else:
                uf2 = FIRMWARE / f"aroundforty-{side.lower()}/zephyr/zmk.uf2"
            image = application_from_uf2(uf2)
            binary = staging / f"{name}.bin"
            binary.write_bytes(image)
            package = staging / f"{name}.zip"
            subprocess.run([
                "adafruit-nrfutil", "dfu", "genpkg", "--dev-type", "0x0052",
                "--sd-req", SD_REQUIREMENTS, "--application", str(binary), str(package),
            ], check=True)
            with zipfile.ZipFile(package) as archive:
                if archive.read(binary.name) != image:
                    raise ValueError(f"{package}: application differs from UF2")

        for package in staging.glob("*.zip"):
            target = OUTPUT / package.name
            package.replace(target)
            print(target)


if __name__ == "__main__":
    main()
