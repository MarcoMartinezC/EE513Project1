"""
Build a small synthetic capture set with the same folder layout and file stems as
the real data, so project1.ipynb can be executed end-to-end (Restart & Run All) in
CI or on a machine without the NEF files. Raw frames are written as .npz fixtures
(Bayer mosaic + black/white levels + EXIF fields); checkerboards as real JPEGs.

The answers are known, so the run doubles as an integration test:
    gain 0.28 DN/e-, read noise 6 e-, dark current 0.30 e-/s,
    green-plane edge blur sigma 1.0 green px (MTF50 = 0.0937 cy/sensor px).

    python tests/make_synthetic_dataset.py /tmp/ee513_synth
    EE513_DATA=/tmp/ee513_synth jupyter nbconvert --execute --to notebook project1.ipynb
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from scipy.special import erf

TRUE = {"gain": 0.28, "read_e": 6.0, "dark_e_s": 0.30, "edge_sigma_green_px": 1.0}
BLACK, WHITE = 1008, 16383
LENS = "NIKKOR Z DX 16-50mm f/3.5-6.3 VR"
rng = np.random.default_rng(2026)


def exif(focal, iso, exposure, focal35):
    return json.dumps({"make": "NIKON CORPORATION", "model": "NIKON Z 50", "lens": LENS,
                       "focal_mm": focal, "focal_35mm": focal35, "iso": iso, "exposure_s": exposure})


def save_raw(path, bayer_dn, ex):
    bayer = np.clip(np.round(bayer_dn), 0, WHITE).astype(np.uint16)
    np.savez(path, bayer=bayer, black=np.full(4, BLACK), white=WHITE, cfa="RGGB", exif=ex)


def mosaic(rgb):
    """RGGB mosaic from a full-resolution RGB image (H, W, 3)."""
    h, w, _ = rgb.shape
    out = np.empty((h, w))
    out[0::2, 0::2] = rgb[0::2, 0::2, 0]
    out[0::2, 1::2] = rgb[0::2, 1::2, 1]
    out[1::2, 0::2] = rgb[1::2, 0::2, 1]
    out[1::2, 1::2] = rgb[1::2, 1::2, 2]
    return out


def expose(electrons):
    """Shot noise + read noise, converted to DN with the true gain, plus black."""
    e = rng.poisson(np.clip(electrons, 0, None)) + rng.normal(0, TRUE["read_e"], electrons.shape)
    return BLACK + TRUE["gain"] * e


# ------------------------------------------------------------------ calibration
def make_calibration(out):
    out.mkdir(parents=True, exist_ok=True)
    W, H = 1600, 1064
    K = np.array([[2400.0, 0, W / 2 + 12], [0, 2400.0, H / 2 - 8], [0, 0, 1]])
    sq = 40                                   # px per square in the flat template
    board = np.kron((np.indices((7, 10)).sum(axis=0) % 2), np.ones((sq, sq)))
    board = np.pad(1 - board, sq, constant_values=1.0)          # white border
    th, tw = board.shape
    tmpl = (board * 200 + 30).astype(np.uint8)
    for i in range(18):
        ang = rng.uniform(-0.5, 0.5, 3)
        R, _ = cv2.Rodrigues(ang)
        t = np.array([rng.uniform(-60, 60), rng.uniform(-40, 40), rng.uniform(520, 760)])
        mm_per_px = 19.9 / sq
        src = np.array([[0, 0], [tw, 0], [tw, th], [0, th]], np.float32)
        obj = np.c_[(src - [tw / 2, th / 2]) * mm_per_px, np.zeros(4)]
        img_pts = (K @ (R @ obj.T + t[:, None])).T
        dst = (img_pts[:, :2] / img_pts[:, 2:]).astype(np.float32)
        Hm = cv2.getPerspectiveTransform(src, dst)
        img = cv2.warpPerspective(tmpl, Hm, (W, H), borderValue=110)
        img = np.clip(img + rng.normal(0, 2, img.shape), 0, 255).astype(np.uint8)
        if i in (5, 6):                       # two deliberately failed detections
            img[:] = 110
        im = Image.fromarray(np.stack([img] * 3, -1))
        ex = im.getexif()
        ex[271], ex[272] = "NIKON CORPORATION", "NIKON Z 50"
        sub = ex.get_ifd(0x8769)
        sub[37386], sub[41989], sub[42036], sub[34855], sub[33434] = 50.0, 75, LENS, 400, 1 / 60
        im.save(out / f"DSC_{1187 + i}.jpeg", exif=ex, quality=95)


# ------------------------------------------------------------------ edges
def make_edges(out):
    out.mkdir(parents=True, exist_ok=True)
    H, W = 3728, 5600
    sigma_sensor = 2.0 * TRUE["edge_sigma_green_px"]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    a = np.deg2rad(5.0)
    x_c = 2 * 1125 + 0.5                       # through the Exercise 2 ROI centre (green px 1125)
    d = (xx - (x_c + np.tan(a) * (yy - 2 * 900))) * np.cos(a)
    scene = 0.08 + 0.7 * 0.5 * (1 + erf(d / (np.sqrt(2) * sigma_sensor)))
    for k in range(5):
        e = scene * 9000.0
        save_raw(out / f"DSC_{1211 + k}.npz", expose(e), exif(50.0, 100, 1 / 125, 75))


# ------------------------------------------------------------------ flats and darks
def make_flats_darks(flat_dir, dark_dir):
    flat_dir.mkdir(parents=True, exist_ok=True)
    dark_dir.mkdir(parents=True, exist_ok=True)
    H, W = 512, 768
    t_list = [0.025, 1 / 30, 0.05, 1 / 13, 0.125, 0.2, 1 / 3, 0.5, 1.0, 2.0, 3.0]
    prnu = 1.0 + 0.01 * rng.standard_normal((H, W))
    shade = 1.0 - 0.25 * (((np.mgrid[0:H, 0:W][1] - W / 2) / (W / 2)) ** 2)
    rate = 39.0 / TRUE["gain"] / 0.025         # e-/s so the first pair sits near 39 DN
    n = 1350
    for t in t_list:
        for _ in range(2):
            save_raw(flat_dir / f"DSC_{n}.npz", expose(rate * t * prnu * shade), exif(26.0, 100, t, 39))
            n += 1
    n = 1280
    for t in [0.025, 0.2, 1.0, 3.0]:
        for _ in range(5):
            save_raw(dark_dir / f"DSC_{n}.npz", expose(np.full((H, W), TRUE["dark_e_s"] * t)), exif(26.0, 100, t, 39))
            n += 1


# ------------------------------------------------------------------ colour
def make_color(out):
    import colour
    out.mkdir(parents=True, exist_ok=True)
    ccd = colour.CCS_COLOURCHECKERS["ColorChecker24 - After November 2014"]
    ref = colour.xyY_to_XYZ(np.array(list(ccd.data.values())))
    lin = np.clip(colour.XYZ_to_RGB(ref, "sRGB", apply_cctf_encoding=False), 0.002, None)
    cam_mix = np.array([[0.85, 0.12, 0.03], [0.10, 0.80, 0.10], [0.02, 0.18, 0.80]])
    cam = lin @ cam_mix.T                          # camera is "a different observer"

    Hq, Wq = 900, 1300                             # quarter-res scene
    yy, xx = np.mgrid[0:Hq, 0:Wq]
    vign = 1.0 - 0.35 * (((xx - Wq / 2) ** 2 + (yy - Hq / 2) ** 2) / ((Wq / 2) ** 2 + (Hq / 2) ** 2))

    def chart_scene():
        sc = np.full((Hq, Wq, 3), 0.35)            # grey table
        cell, gap = 95, 14                         # portrait chart: 6 rows x 4 cols
        grid = np.rot90(cam.reshape(4, 6, 3), 1)   # rotated like the real photos
        h0, w0 = 120, 420
        ch, cw = 6 * cell + 7 * gap, 4 * cell + 5 * gap
        sc[h0:h0 + ch, w0:w0 + cw] = 0.03
        for r in range(6):
            for c in range(4):
                y = h0 + gap + r * (cell + gap)
                x = w0 + gap + c * (cell + gap)
                sc[y:y + cell, x:x + cell] = grid[r, c]
        return sc

    illums = {1404: np.array([1.35, 1.0, 0.62]), 1408: np.array([1.15, 1.0, 0.75]),
              1412: np.array([1.0, 1.0, 0.95]), 1420: np.array([0.95, 1.0, 1.05])}
    for base, ill in illums.items():
        exp_s = 1 / 60 if base < 1420 else 1 / 125
        for k in range(4):
            stem = base + k
            sc = np.full((Hq, Wq, 3), 0.85) if k == 3 else chart_scene()
            full = np.kron(sc * ill * vign[..., None], np.ones((2, 2, 1)))
            e = mosaic(full) * 6000.0
            save_raw(out / f"DSC_{stem}.npz", expose(e), exif(16.0, 400, exp_s, 24))


if __name__ == "__main__":
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/ee513_synth")
    make_calibration(root / "calibration")
    make_edges(root / "edges")
    make_flats_darks(root / "flats", root / "darks")
    make_color(root / "color")
    (root / "TRUTH.json").write_text(json.dumps(TRUE, indent=2))
    print(f"synthetic dataset written to {root}")
