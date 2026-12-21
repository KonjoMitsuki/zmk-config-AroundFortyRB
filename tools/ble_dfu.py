"""Fetch the pushed AroundFortyRB build and optionally update via Windows BLE."""

import argparse
import asyncio
import hashlib
import json
import logging
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
import zipfile


REPO = "KonjoMitsuki/zmk-config-AroundFortyRB"
ROOT = Path(__file__).resolve().parents[1] / "build" / "dfu"
REV = "409e4b75d55c8d75859022217dfba0db33730f16"
LIB_SHA256 = "90da46edd370ca9a893aa1ee18585fd814b50e088af4877772351f3eaf34b8a3"
SIDES = {"left": "L", "right": "R", "both": "LR", "check": ""}


def fetch(sha, branch):
    endpoint = f"repos/{REPO}/actions/runs?event=push&head_sha={sha}"
    print(f"{branch} @ {sha[:10]} のビルドを確認中…")
    for _ in range(12):
        runs = json.loads(subprocess.check_output(["gh.exe", "api", endpoint]))
        run = next((r for r in runs["workflow_runs"]
                    if r["path"] == ".github/workflows/build.yml"
                    and r["head_sha"] == sha and r["head_branch"] == branch), None)
        if run:
            break
        time.sleep(5)
    else:
        raise SystemExit("このブランチとコミットのビルドがありません。git push を確認してください。")

    run_id = str(run["id"])
    print(run["html_url"])
    if run["status"] != "completed":
        subprocess.run(["gh.exe", "run", "watch", run_id, "-R", REPO, "--exit-status"], check=True)
    elif run["conclusion"] != "success":
        raise SystemExit(f"ビルド未成功 ({run['conclusion']})。転送しません。")

    dest = ROOT / run_id / str(run["run_attempt"])
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            staging = Path(tmp) / "packages"
            subprocess.run(["gh.exe", "run", "download", run_id, "-R", REPO,
                            "-n", "ble-dfu", "-D", str(staging)], check=True)
            staging.rename(dest)
    return dest


def load_library():
    # Keep the Windows wheels and the pinned upstream DFU code out of the user's Python.
    deps = ROOT / f"bleak-2.1.1-{sys.implementation.cache_tag}-{REV[:8]}"
    if not deps.exists():
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            target = Path(tmp) / "deps"
            subprocess.run([sys.executable, "-I", "-m", "pip", "install", "-q",
                            "--only-binary=:all:", "--target", str(target), "bleak==2.1.1"], check=True)
            target.rename(deps)
    lib = deps / "dfu_lib.py"
    if lib.exists():
        source = lib.read_bytes()
    else:
        with urlopen(f"https://raw.githubusercontent.com/recrof/nrf_dfu_py/{REV}/dfu_lib.py",
                     timeout=30) as response:
            source = response.read()
    if hashlib.sha256(source).hexdigest() != LIB_SHA256:
        raise SystemExit(f"{lib} のチェックサムが一致しません。")
    if not lib.exists():
        lib.write_bytes(source)
    sys.path.insert(0, str(deps))
    import dfu_lib
    return dfu_lib


def package(lib, directory, side):
    name = f"AroundForty-RB_{side}"
    path = directory / (name + ".zip")
    def progress(percent):
        print(f"\r{side} {percent}%", end="\n" if percent == 100 else "")

    dfu = lib.NordicLegacyDFU(str(path), prn=8, packet_delay=0.4, high_mtu=False,
                              progress_callback=progress)
    dfu.parse_zip()
    manifest = dfu.manifest["manifest"]
    app = manifest.get("application", {})
    if (set(manifest) != {"application", "dfu_version"}
            or app.get("bin_file") != name + ".bin" or app.get("dat_file") != name + ".dat"
            or not dfu.bin_data or not dfu.dat_data):
        raise SystemExit(f"{path} の更新先または種類が不正です。")
    print(f"{path.name}  {dfu.app_size:,} bytes")
    return dfu


async def scan(lib):
    devices = await lib.BleakScanner.discover(timeout=5, return_adv=True)
    return {dev.address: dev for dev, adv in devices.values()
            if (adv.local_name or dev.name) == "AdaDFU"}


async def update(lib, dfu, side, addresses):
    print("まだキーを押さずにお待ちください。周辺を確認中…")
    if await scan(lib):
        raise SystemExit("すでに AdaDFU が見えています。通常起動に戻してから再実行してください。")
    key = "左の G" if side == "L" else "右の H"
    if side not in addresses:
        print("初回は左右を自動判別できません。指定した側だけを DFU モードにしてください。")
    print(f"右下の Settings を0.2秒以上押したまま {key} を2秒長押ししてください。検出すると自動転送します。")
    for _ in range(24):
        found = await scan(lib)
        if found:
            break
    else:
        raise SystemExit("2分以内に AdaDFU が検出されませんでした。")
    if len(found) != 1:
        raise SystemExit("AdaDFU が複数あります。転送しません。")
    address, device = next(iter(found.items()))
    if addresses.get(side, address) != address or addresses.get("R" if side == "L" else "L") == address:
        raise SystemExit(f"{address} が登録済みの左右と一致しません。転送しません。")

    # The keyboard is already in the bootloader. Do not jump and rediscover by UUID.
    print(f"{side} → AdaDFU ({address})")
    try:
        await dfu.perform_update(device)
    except Exception as error:
        raise SystemExit(f"{side} の転送失敗。{error}  復旧手順は docs/ble-dfu.md を確認してください。") from error
    addresses[side] = address
    (ROOT / "addresses.json").write_text(json.dumps(addresses, indent=2))
    print(f"{side} の転送完了。再接続後に左右の入力を確認してください。")


async def main():
    parser = argparse.ArgumentParser(prog="./dfu", description=__doc__)
    parser.add_argument("sha", help=argparse.SUPPRESS)
    parser.add_argument("branch", help=argparse.SUPPRESS)
    parser.add_argument("target", choices=SIDES, nargs="?", default="check")
    args = parser.parse_args()
    directory = fetch(args.sha, args.branch)
    print(directory)
    lib = load_library()
    packages = {side: package(lib, directory, side) for side in "LR"}
    if args.target == "check":
        print("確認完了。書き込みは行っていません。")
        return
    saved = ROOT / "addresses.json"
    addresses = json.loads(saved.read_text()) if saved.exists() else {}
    for side in SIDES[args.target]:
        if side == "R" and args.target == "both":
            input("左右が再接続して G と H を入力できたら Enter で右へ進みます。")
        await update(lib, packages[side], side, addresses)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        asyncio.run(main())
    except (OSError, subprocess.CalledProcessError, zipfile.BadZipFile, KeyboardInterrupt, EOFError) as exc:
        sys.exit(f"DFU を中止しました。{exc}")
