"""Download and verify UCI Online Retail II (dataset #502) into data/raw/manual/.

Usage:
    python scripts/download_uci.py
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANUAL_DIR = ROOT / "data" / "raw" / "manual"
ZIP_PATH = MANUAL_DIR / "online_retail_II.zip"
XLSX_PATH = MANUAL_DIR / "online_retail_II.xlsx"
UCI_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
EXPECTED_GIT_BLOB_SHA1 = "47b49d0acea9a5b1895997e9df1fc435c42addc9"


def git_blob_sha1(path: Path) -> str:
    data = path.read_bytes()
    header = f"blob {len(data)}\0".encode("ascii")
    return hashlib.sha1(header + data).hexdigest()


def download_zip(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if curl:
        subprocess.run([curl, "-fL", "-o", str(dest), url], check=True)
        return
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as fh:
        shutil.copyfileobj(resp, fh)


def main() -> int:
    MANUAL_DIR.mkdir(parents=True, exist_ok=True)
    if XLSX_PATH.exists():
        digest = git_blob_sha1(XLSX_PATH)
        if digest == EXPECTED_GIT_BLOB_SHA1:
            print(f"[ok] {XLSX_PATH} already present and verified (git blob {digest[:12]})")
            return 0
        print(f"[warn] existing {XLSX_PATH} hash {digest} != expected {EXPECTED_GIT_BLOB_SHA1}; re-downloading")

    print(f"Downloading {UCI_URL} -> {ZIP_PATH} ...")
    download_zip(UCI_URL, ZIP_PATH)

    with zipfile.ZipFile(ZIP_PATH) as zf:
        names = zf.namelist()
        if "online_retail_II.xlsx" not in names:
            raise RuntimeError(f"Expected online_retail_II.xlsx inside zip, found {names}")
        zf.extract("online_retail_II.xlsx", path=MANUAL_DIR)

    ZIP_PATH.unlink(missing_ok=True)
    digest = git_blob_sha1(XLSX_PATH)
    if digest != EXPECTED_GIT_BLOB_SHA1:
        raise RuntimeError(f"Hash mismatch for {XLSX_PATH}: got {digest}, expected {EXPECTED_GIT_BLOB_SHA1}")
    print(f"[ok] extracted and verified {XLSX_PATH} ({XLSX_PATH.stat().st_size:,} bytes, git blob {digest})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
