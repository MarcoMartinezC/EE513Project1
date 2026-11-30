"""
Download the raw captures listed in data_manifest.json (GitHub Release assets),
check every SHA-256, and unpack them into data/<series>/.

    python scripts/fetch_data.py            # everything (~2 GB)
    python scripts/fetch_data.py flats darks  # only some series

Files already present with the right checksum are skipped.
"""
import hashlib
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def series_complete(entry):
    d = ROOT / "data" / entry["series"]
    return all((d / n).exists() and sha256(d / n) == h for n, h in entry["files"].items())


def download(url, dest):
    print(f"  downloading {url}")
    with urllib.request.urlopen(url) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length", 0))
        done = 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            if total:
                print(f"\r  {done/2**20:7.1f} / {total/2**20:7.1f} MiB", end="", flush=True)
    print()


def main(wanted):
    manifest = json.loads((ROOT / "data_manifest.json").read_text())
    cache = ROOT / "dist"
    cache.mkdir(exist_ok=True)
    for entry in manifest["archives"]:
        if wanted and entry["series"] not in wanted:
            continue
        print(f"{entry['series']}: {len(entry['files'])} files")
        if series_complete(entry):
            print("  already present and verified")
            continue
        zpath = cache / entry["name"]
        if not (zpath.exists() and sha256(zpath) == entry["sha256"]):
            download(f"{manifest['release_base']}/{entry['name']}", zpath)
            if sha256(zpath) != entry["sha256"]:
                raise SystemExit(f"  checksum mismatch for {zpath.name}; delete it and retry")
        with zipfile.ZipFile(zpath) as z:
            z.extractall(ROOT / "data")
        if not series_complete(entry):
            raise SystemExit(f"  extracted files for {entry['series']} do not match the manifest")
        print("  verified")
    print("Data ready in", ROOT / "data")


if __name__ == "__main__":
    main(set(sys.argv[1:]))
