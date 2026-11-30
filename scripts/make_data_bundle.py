"""
Run this ONCE on the machine that has the original captures (your MacBook).

It gathers exactly the files the notebook uses into data/<series>/, packs each
series into dist/<series>.zip for upload as GitHub Release assets, and writes
data_manifest.json (SHA-256 of every file and archive) for scripts/fetch_data.py.

    python scripts/make_data_bundle.py \
        --calibration ~/Documents/PSU/EE513/lecture_notebooks/Project1/converted_images \
        --edges       ~/Documents/PSU/EE513/lecture_notebooks/Images/edge_images \
        --flats       ~/Documents/PSU/EE513/lecture_notebooks/Images/flats \
        --darks       ~/Documents/PSU/EE513/lecture_notebooks/Images/darks \
        --color       ~/Documents/PSU/EE513/lecture_notebooks/Images/color_charts

Then upload every dist/*.zip to a release tagged `data-v1`
(GitHub -> Releases -> Draft a new release, or `gh release create data-v1 dist/*.zip`)
and commit data_manifest.json.
"""
import argparse
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUFFIXES = {
    "calibration": {".jpg", ".jpeg"},
    "edges": {".nef"}, "flats": {".nef"}, "darks": {".nef"}, "color": {".nef"},
}
DEFAULT_BASE = "https://github.com/MarcoMartinezC/EE513Project1/releases/download/data-v1"


def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k in SUFFIXES:
        ap.add_argument(f"--{k}", type=Path, required=True, help=f"folder holding the {k} captures")
    ap.add_argument("--release-base", default=DEFAULT_BASE)
    ap.add_argument("--no-copy", action="store_true", help="only zip/hash; do not copy into data/")
    args = ap.parse_args()

    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    manifest = {"release_base": args.release_base, "archives": []}
    for series, sufs in SUFFIXES.items():
        src = getattr(args, series).expanduser()
        files = sorted(p for p in src.iterdir() if p.suffix.lower() in sufs)
        if not files:
            raise SystemExit(f"no {sorted(sufs)} files in {src}")
        dst = ROOT / "data" / series
        if not args.no_copy:
            dst.mkdir(parents=True, exist_ok=True)
            for p in files:
                if not (dst / p.name).exists():
                    shutil.copy2(p, dst / p.name)
        zpath = dist / f"{series}.zip"
        with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_STORED) as z:  # NEF/JPEG are already compressed
            for p in files:
                z.write(p, arcname=f"{series}/{p.name}")
        entry = {"name": zpath.name, "series": series, "bytes": zpath.stat().st_size,
                 "sha256": sha256(zpath), "files": {p.name: sha256(p) for p in files}}
        manifest["archives"].append(entry)
        print(f"{series:<12} {len(files):>3} files  {entry['bytes']/2**20:8.1f} MiB  -> {zpath}")
        if entry["bytes"] > 2 * 2**30:
            print("  WARNING: over GitHub's 2 GiB per-asset limit; split this folder")

    (ROOT / "data_manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"\nWrote data_manifest.json. Upload dist/*.zip to the release at {args.release_base.rsplit('/', 1)[0]}/")


if __name__ == "__main__":
    main()
