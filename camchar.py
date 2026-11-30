"""
camchar.py -- measurement code for EE 513 Project 1 (Nikon Z50 characterization).

Every number in results.json is produced by a function in this file, called from
project1.ipynb on the raw captures. test_characterization.py exercises the same
functions on synthetic data with known answers, so the tests check the code that
produced the reported numbers (not a copy of it).

Sections
    1. File I/O and metadata (rawpy / tifffile / Pillow)
    2. Bayer helpers (no demosaicing anywhere in a measurement)
    3. Geometry (checkerboard detection, calibration)
    4. Spatial resolution (ISO 12233-style slanted edge)
    5. Noise (photon transfer, dark frames, dynamic range)
    6. Colour (flat field, ColorChecker sampling, white balance, CCM, CIEDE2000)
    7. results.json helpers
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import numpy as np

RAW_SUFFIXES = {".nef", ".dng", ".npz"}      # .npz = synthetic test fixtures only
JPEG_SUFFIXES = {".jpg", ".jpeg"}


# =============================================================================
# 1. File I/O and metadata
# =============================================================================
@dataclass
class RawFrame:
    """Undemosaiced sensor data plus the metadata needed to linearize it."""
    bayer: np.ndarray            # raw_image_visible, uint16, shape (H, W)
    black_per_channel: np.ndarray  # length 4, in raw_pattern index order
    white_level: int
    cfa: str                     # e.g. "RGGB", read from the file, never assumed
    path: Path = None

    @property
    def black(self) -> float:
        return float(np.mean(self.black_per_channel))


def cfa_string(raw_pattern, color_desc) -> str:
    """'RGGB'-style string from rawpy's raw_pattern (2x2 indices) and color_desc (b'RGBG')."""
    desc = color_desc.decode() if isinstance(color_desc, (bytes, bytearray)) else str(color_desc)
    pat = np.asarray(raw_pattern)
    return "".join(desc[int(pat[i, j])] for i in range(2) for j in range(2))


def read_raw(path) -> RawFrame:
    """Read the visible Bayer mosaic and its black/white levels."""
    path = Path(path)
    if path.suffix.lower() == ".npz":                      # synthetic fixture
        z = np.load(path, allow_pickle=False)
        return RawFrame(bayer=z["bayer"], black_per_channel=np.asarray(z["black"], float),
                        white_level=int(z["white"]), cfa=str(z["cfa"]), path=path)
    import rawpy
    with rawpy.imread(str(path)) as raw:
        return RawFrame(
            bayer=raw.raw_image_visible.copy(),
            black_per_channel=np.asarray(raw.black_level_per_channel, float),
            white_level=int(raw.white_level),
            cfa=cfa_string(raw.raw_pattern, raw.color_desc),
            path=path,
        )


def _ratio(v):
    """EXIF rationals arrive as (num, den) tuples, IFDRational, or plain numbers."""
    if v is None:
        return None
    if isinstance(v, (tuple, list)):
        if len(v) == 2 and v[1]:
            return float(v[0]) / float(v[1])
        return _ratio(v[0]) if len(v) else None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def read_exif(path) -> dict:
    """Camera identity and exposure settings from a NEF/DNG (tifffile), a JPEG (Pillow)
    or a synthetic .npz. Keys: make, model, lens, focal_mm, focal_35mm, iso, exposure_s."""
    path = Path(path)
    suf = path.suffix.lower()
    if suf == ".npz":
        z = np.load(path, allow_pickle=False)
        return json.loads(str(z["exif"]))
    if suf in JPEG_SUFFIXES:
        from PIL import Image
        from PIL.ExifTags import IFD
        with Image.open(path) as im:
            ex = im.getexif()
            sub = ex.get_ifd(IFD.Exif)
            iso = sub.get(34855)
            return {
                "make": str(ex.get(271, "")).strip(), "model": str(ex.get(272, "")).strip(),
                "lens": str(sub.get(42036, "unknown")).strip(),
                "focal_mm": _ratio(sub.get(37386)), "focal_35mm": sub.get(41989),
                "iso": int(iso[0] if isinstance(iso, (tuple, list)) else iso) if iso else None,
                "exposure_s": _ratio(sub.get(33434)),
            }
    import tifffile
    with tifffile.TiffFile(path) as t:
        p = t.pages[0]
        exif = p.tags["ExifTag"].value if "ExifTag" in p.tags else {}
        iso = exif.get("ISOSpeedRatings", exif.get("PhotographicSensitivity"))
        return {
            "make": str(p.tags["Make"].value).strip() if "Make" in p.tags else "",
            "model": str(p.tags["Model"].value).strip() if "Model" in p.tags else "",
            "lens": str(exif.get("LensModel", "unknown")).strip(),
            "focal_mm": _ratio(exif.get("FocalLength")),
            "focal_35mm": exif.get("FocalLengthIn35mmFilm"),
            "iso": int(iso[0] if isinstance(iso, (tuple, list)) else iso) if iso else None,
            "exposure_s": _ratio(exif.get("ExposureTime")),
        }


def lens_id(path) -> tuple:
    """(lens model, focal length mm, 35 mm equivalent) -- the Project 1 identity check."""
    e = read_exif(path)
    fl = None if e["focal_mm"] is None else round(e["focal_mm"], 3)
    return (e["lens"], fl, e["focal_35mm"])


def assert_single_state(paths, name, check_iso=False):
    """Assert one lens/zoom state (and optionally one ISO) across a capture series.
    Returns the shared (lens_id, iso)."""
    ids = {lens_id(p) for p in paths}
    assert len(ids) == 1, f"{name}: more than one lens/zoom state: {ids}"
    iso = None
    if check_iso:
        isos = {read_exif(p)["iso"] for p in paths}
        assert len(isos) == 1, f"{name}: more than one ISO: {isos}"
        iso = isos.pop()
    return ids.pop(), iso


def has_noise_profile(path) -> bool:
    """True if a DNG-style NoiseProfile tag (51041, 0xC761) is present in any IFD."""
    path = Path(path)
    if path.suffix.lower() == ".npz":
        return False
    import tifffile
    with tifffile.TiffFile(path) as t:
        for page in t.pages:
            if 51041 in page.tags or "NoiseProfile" in page.tags:
                return True
    return False


def list_files(folder, suffixes) -> list[Path]:
    folder = Path(folder)
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in suffixes)


def find_by_stem(folder, stem) -> Path:
    """Resolve 'DSC_1404' to DSC_1404.NEF (or .npz for synthetic fixtures)."""
    for p in list_files(folder, RAW_SUFFIXES | JPEG_SUFFIXES):
        if p.stem == stem:
            return p
    raise FileNotFoundError(f"{stem} not found in {folder}")


# =============================================================================
# 2. Bayer helpers
# =============================================================================
def cfa_offsets(cfa: str) -> dict:
    """Map 'R', 'G1', 'G2', 'B' to (row, col) offsets inside the 2x2 tile."""
    assert len(cfa) == 4 and sorted(cfa) == sorted("RGGB"), f"unsupported CFA {cfa!r}"
    out, g = {}, 0
    for k, ch in enumerate(cfa):
        rc = divmod(k, 2)
        if ch == "G":
            g += 1
            out[f"G{g}"] = rc
        else:
            out[ch] = rc
    return out


def bayer_plane(bayer, cfa, channel) -> np.ndarray:
    """One colour site of the mosaic at quarter resolution (no interpolation)."""
    r, c = cfa_offsets(cfa)[channel]
    return bayer[r::2, c::2]


def quarter_res_rgb(frame: RawFrame, saturation=None) -> np.ndarray:
    """Linear [R, mean(G1, G2), B] image at quarter resolution, black-subtracted and
    divided by the span from black to saturation (clipped to [0, 1])."""
    sat = frame.white_level if saturation is None else saturation
    lin = (frame.bayer.astype(np.float64) - frame.black) / (sat - frame.black)
    lin = np.clip(lin, 0.0, 1.0)
    R = bayer_plane(lin, frame.cfa, "R")
    G = 0.5 * (bayer_plane(lin, frame.cfa, "G1") + bayer_plane(lin, frame.cfa, "G2"))
    B = bayer_plane(lin, frame.cfa, "B")
    return np.stack([R, G, B], axis=-1)


def center_crop(a, size):
    h, w = a.shape[:2]
    y0, x0 = h // 2 - size // 2, w // 2 - size // 2
    return a[y0:y0 + size, x0:x0 + size]


# =============================================================================
# 3. Geometry
# =============================================================================
def checkerboard_object_points(board, square_mm):
    objp = np.zeros((board[0] * board[1], 3), np.float32)
    objp[:, :2] = np.mgrid[0:board[0], 0:board[1]].T.reshape(-1, 2) * square_mm
    return objp


def detect_checkerboard(gray, board, detect_scale=0.5):
    """Find inner corners on a downscaled copy (fast on misses), then refine at full
    resolution with cornerSubPix. Returns (N,1,2) float32 corners or None."""
    import cv2
    small = cv2.resize(gray, None, fx=detect_scale, fy=detect_scale, interpolation=cv2.INTER_AREA)
    flags = cv2.CALIB_CB_ADAPTIVE_THRESH + cv2.CALIB_CB_NORMALIZE_IMAGE
    ok, corners = cv2.findChessboardCorners(small, board, flags)
    if not ok:
        return None
    corners = (corners / detect_scale).astype(np.float32)
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001)
    return cv2.cornerSubPix(gray, corners, (11, 11), (-1, -1), crit)


def calibrate(obj_points, img_points, image_size, flags=0):
    """cv2.calibrateCameraExtended wrapper. Standard deviations come from the
    Jacobian at the solution. Returns a dict of plain floats/arrays."""
    import cv2
    rms, K, dist, rvecs, tvecs, std_int, _std_ext, per_view = cv2.calibrateCameraExtended(
        obj_points, img_points, image_size, None, None, flags=flags)
    std = np.asarray(std_int, float).ravel()
    d = np.asarray(dist, float).ravel()
    per_view = np.asarray(per_view, float).ravel()
    return {
        "rms": float(rms), "K": K, "dist": d, "rvecs": rvecs, "tvecs": tvecs,
        "fx": float(K[0, 0]), "fy": float(K[1, 1]), "cx": float(K[0, 2]), "cy": float(K[1, 2]),
        "fx_std": std[0], "fy_std": std[1], "cx_std": std[2], "cy_std": std[3],
        "k1": d[0], "k2": d[1], "p1": d[2], "p2": d[3], "k3": d[4] if d.size > 4 else 0.0,
        "k1_std": std[4], "k2_std": std[5], "p1_std": std[6], "p2_std": std[7],
        "k3_std": std[8] if std.size > 8 else float("nan"),
        "per_view_rms": per_view,
        "rms_sem": float(np.std(per_view, ddof=1) / np.sqrt(per_view.size)) if per_view.size > 1 else float("nan"),
    }


def max_line_deviation(points):
    """Largest perpendicular distance (px) of points from their best-fit line."""
    import cv2
    pts = np.asarray(points, np.float32).reshape(-1, 2)
    vx, vy, x0, y0 = cv2.fitLine(pts, cv2.DIST_L2, 0, 0.01, 0.01).ravel()
    return float(np.max(np.abs((pts[:, 0] - x0) * (-vy) + (pts[:, 1] - y0) * vx)))


# =============================================================================
# 4. Spatial resolution: slanted edge
# =============================================================================
def slanted_edge_mtf(roi, oversample=4, half_window=16.0):
    """Slanted-edge MTF of a single-channel ROI containing one straight edge.

    Steps: orient the edge to be near-vertical and dark-to-bright; locate the edge
    in every row (gradient centroid, two passes, outlier rows rejected); fit a line;
    project every pixel onto the edge normal; bin into an `oversample`x ESF;
    differentiate to the LSF; Hann window; FFT; correct for the finite-difference
    derivative; normalize at DC.

    Frequencies are in cycles per pixel *of the array passed in*. Returns a dict
    with freq, mtf, mtf50 (NaN if MTF never falls below 0.5), esf, lsf, the edge
    angle in degrees, and quality flags.
    """
    roi = np.asarray(roi, dtype=np.float64)
    transposed = False
    if np.abs(np.diff(roi, axis=0)).sum() > np.abs(np.diff(roi, axis=1)).sum():
        roi, transposed = roi.T, True                       # near-horizontal edge
    if roi[:, -5:].mean() < roi[:, :5].mean():
        roi = roi[:, ::-1]                                  # dark -> bright, left -> right
    h, w = roi.shape
    rows, cols = np.arange(h, dtype=float), np.arange(w, dtype=float)
    grad = np.gradient(roi, axis=1)

    # pass 1: smoothed gradient peak in each row
    k = np.ones(5) / 5.0
    gs = np.apply_along_axis(lambda r: np.convolve(r, k, mode="same"), 1, grad)
    m, b = np.polyfit(rows, cols[np.argmax(gs, axis=1)].astype(float), 1)

    # pass 2 (twice): gradient centroid within +/-8 px of the current line
    for _ in range(2):
        cent = np.empty(h)
        for r in range(h):
            sel = np.abs(cols - (m * r + b)) <= 8.0
            wr = np.clip(grad[r, sel], 0, None)
            cent[r] = (cols[sel] * wr).sum() / wr.sum() if wr.sum() > 0 else np.nan
        good = np.isfinite(cent)
        resid = cent[good] - (m * rows[good] + b)
        mad = 1.4826 * np.median(np.abs(resid - np.median(resid))) + 1e-9
        keep = np.zeros(h, bool)
        keep[np.where(good)[0][np.abs(resid) <= 4 * mad + 0.5]] = True
        m, b = np.polyfit(rows[keep], cent[keep], 1)

    # project onto the edge normal and bin
    rr, cc = np.meshgrid(rows, cols, indexing="ij")
    dist = (cc - (m * rr + b)) * np.cos(np.arctan(m))
    max_d = float(min(half_window, w / 2.0 - 2))
    step = 1.0 / oversample
    edges = np.arange(-max_d, max_d + step / 2, step)
    idx = np.digitize(dist.ravel(), edges)
    vals = roi.ravel()
    nb = len(edges) - 1
    counts = np.bincount(idx, minlength=nb + 2)[1:nb + 1]
    sums = np.bincount(idx, weights=vals, minlength=nb + 2)[1:nb + 1]
    esf = np.full(nb, np.nan)
    esf[counts > 0] = sums[counts > 0] / counts[counts > 0]
    if np.isnan(esf).any():                                # fill empty bins by interpolation
        x = np.arange(nb)
        ok = ~np.isnan(esf)
        esf = np.interp(x, x[ok], esf[ok])

    lsf = np.diff(esf) / step
    lsf_w = lsf * np.hanning(len(lsf))
    spec = np.abs(np.fft.rfft(lsf_w))
    freq = np.fft.rfftfreq(len(lsf_w), d=step)
    mtf = spec / spec[0] if spec[0] > 0 else spec
    corr = np.sinc(freq * step)                            # forward-difference derivative
    mtf = np.where(corr > 0.1, mtf / np.where(corr > 0.1, corr, 1), mtf)

    sel = freq <= 1.0
    freq, mtf = freq[sel], mtf[sel]
    below = np.where(mtf < 0.5)[0]
    if below.size and below[0] > 0:
        i1 = below[0]
        f0, f1, m0, m1 = freq[i1 - 1], freq[i1], mtf[i1 - 1], mtf[i1]
        mtf50 = float(f0 + (0.5 - m0) * (f1 - f0) / (m1 - m0))
    else:
        mtf50 = float("nan")

    angle = float(np.degrees(np.arctan(m)))
    return {
        "freq": freq, "mtf": mtf, "mtf50": mtf50, "esf": esf, "lsf": lsf,
        "esf_x": 0.5 * (edges[:-1] + edges[1:]), "angle_deg": angle, "transposed": transposed,
        "rows_used": int(keep.sum()), "min_bin_count": int(counts.min()),
        "phase_span_px": float(abs(m) * h),
        "ok": bool(np.isfinite(mtf50) and 1.0 <= abs(angle) <= 20.0 and abs(m) * h >= 1.0),
    }


def gaussian_mtf50(sigma_px):
    """MTF50 (cy/px) of a Gaussian PSF: exp(-2 pi^2 sigma^2 f^2) = 0.5."""
    return math.sqrt(math.log(2.0) / 2.0) / (math.pi * sigma_px)


# =============================================================================
# 5. Noise
# =============================================================================
def flat_pair_stats(a, b, black, white):
    """Mean above black, half the variance of the difference, single-frame variance,
    and the fraction of pixels at or above the white level, for one flat-field pair."""
    a = np.asarray(a, np.float64)
    b = np.asarray(b, np.float64)
    return {
        "mean_dn": 0.5 * (a.mean() + b.mean()) - black,
        "var_pair_dn2": 0.5 * np.var(a - b),
        "var_single_dn2": np.var(a),
        "clip_frac": float(max((a >= white).mean(), (b >= white).mean())),
        "n_pix": a.size,
    }


def fit_ptc(mean_dn, var_dn2, weighted=False):
    """Fit var = K * mean + c. Returns gain K (DN/e-), read noise sqrt(c)/K (e-) and
    their 1-sigma uncertainties from the fit covariance (propagated with the K-c
    covariance). weighted=True uses w = 1/var (sigma of a variance estimate is
    proportional to the variance), otherwise ordinary least squares."""
    mu = np.asarray(mean_dn, float)
    var = np.asarray(var_dn2, float)
    w = 1.0 / var if weighted else None
    (K, c), cov = np.polyfit(mu, var, 1, w=w, cov=True)
    out = {"gain": float(K), "gain_unc": float(np.sqrt(cov[0, 0])),
           "intercept_dn2": float(c), "intercept_unc_dn2": float(np.sqrt(cov[1, 1])),
           "read_noise_dn": float("nan"), "read_noise_e": float("nan"),
           "read_noise_e_unc": float("nan"), "weighted": weighted}
    if c > 0:
        r = np.sqrt(c) / K
        J = np.array([-np.sqrt(c) / K**2, 1.0 / (2.0 * K * np.sqrt(c))])
        out.update(read_noise_dn=float(np.sqrt(c)), read_noise_e=float(r),
                   read_noise_e_unc=float(np.sqrt(J @ cov @ J)))
    return out


def read_noise_from_dark_pairs(planes):
    """Read noise (DN) from consecutive pairs of equal-exposure dark frames:
    sigma^2 = Var(A - B) / 2 cancels fixed-pattern offsets. Returns
    (sigma_dn, sigma_dn_uncertainty, per-pair sigmas)."""
    s = [np.sqrt(0.5 * np.var(planes[i].astype(float) - planes[i + 1].astype(float)))
         for i in range(0, len(planes) - 1, 2)]
    s = np.asarray(s)
    if len(s) == 0:
        return float("nan"), float("nan"), s
    n_pix = planes[0].size
    # sampling uncertainty of a standard deviation from n_pix values, per pair, averaged over pairs
    stat = float(np.mean(s) / np.sqrt(2.0 * (n_pix - 1)) / np.sqrt(len(s)))
    spread = float(np.std(s, ddof=1) / np.sqrt(len(s))) if len(s) > 1 else 0.0
    return float(np.mean(s)), max(stat, spread), s


def theil_sen_outliers(t, y, n_mad=5.0, floor=0.05):
    """Flag points far from a robust (Theil-Sen) line. Returns a boolean mask."""
    t = np.asarray(t, float)
    y = np.asarray(y, float)
    i, j = np.triu_indices(len(t), k=1)
    dt = t[j] - t[i]
    slopes = (y[j] - y[i])[dt != 0] / dt[dt != 0]
    s = np.median(slopes)
    icpt = np.median(y - s * t)
    r = y - (s * t + icpt)
    mad = 1.4826 * np.median(np.abs(r - np.median(r)))
    return np.abs(r) > max(n_mad * mad, floor)


def fit_dark_current(t_s, mean_above_black_dn, gain, gain_unc):
    """Line through dark-frame mean vs exposure time; slope converted to e-/s with
    the PTC gain. Also returns a one-sided ~95% upper limit (slope + 2 sigma)."""
    t = np.asarray(t_s, float)
    y = np.asarray(mean_above_black_dn, float)
    (s, c), cov = np.polyfit(t, y, 1, cov=True)
    s_unc = float(np.sqrt(cov[0, 0]))
    dc = s / gain
    dc_unc = float(np.hypot(s_unc / gain, s * gain_unc / gain**2))
    return {"slope_dn_s": float(s), "slope_unc_dn_s": s_unc, "offset_dn": float(c),
            "dark_current_e_s": float(dc), "dark_current_unc_e_s": dc_unc,
            "upper95_e_s": float((s + 2 * s_unc) / gain),
            "significant": bool(abs(s) > 2 * s_unc)}


def snr_threshold_signal_e(read_noise_e, snr):
    """Signal (e-) at which shot + read noise gives the requested SNR."""
    return 0.5 * (snr**2 + math.sqrt(snr**4 + 4 * snr**2 * read_noise_e**2))


def dynamic_range(full_scale_dn, gain, gain_unc, read_noise_e, read_noise_e_unc):
    """Dynamic range in stops under two conventions:
         SNR = 1 floor:  log2(full well / read noise)
         SNR = 10 floor: log2(full well / signal where SNR = 10)
    Uncertainties propagated from gain and read noise."""
    fw = full_scale_dn / gain
    fw_unc = fw * gain_unc / gain
    dr1 = math.log2(fw / read_noise_e)
    dr1_unc = math.hypot(fw_unc / fw, read_noise_e_unc / read_noise_e) / math.log(2)
    s10 = snr_threshold_signal_e(read_noise_e, 10.0)
    dr10 = math.log2(fw / s10)
    eps = 1e-6 * read_noise_e
    ds10 = (snr_threshold_signal_e(read_noise_e + eps, 10) - s10) / eps * read_noise_e_unc
    dr10_unc = math.hypot(fw_unc / fw, ds10 / s10) / math.log(2)
    return {"full_well_e": fw, "full_well_unc_e": fw_unc,
            "dr_snr1_stops": dr1, "dr_snr1_unc": dr1_unc,
            "dr_snr10_stops": dr10, "dr_snr10_unc": dr10_unc,
            "signal_at_snr10_e": s10}


# =============================================================================
# 6. Colour
# =============================================================================
PATCH_NAMES = ["dark skin", "light skin", "blue sky", "foliage", "blue flower", "bluish green",
               "orange", "purplish blue", "moderate red", "purple", "yellow green", "orange yellow",
               "blue", "green", "red", "yellow", "magenta", "cyan",
               "white", "neutral 8", "neutral 6.5", "neutral 5", "neutral 3.5", "black"]


def reference_xyz():
    """ColorChecker24 - After November 2014 (xyY -> XYZ), standard 1..24 order."""
    import colour
    cc = colour.CCS_COLOURCHECKERS["ColorChecker24 - After November 2014"]
    return colour.xyY_to_XYZ(np.array(list(cc.data.values())))


def flat_field_from_white(white_rgb, sigma=50.0, center=100):
    """Per-channel lens/illumination shading map from a white sheet: blur, normalize
    each channel to its own centre, floor at 0.05 to avoid division blow-ups."""
    import cv2
    sm = cv2.GaussianBlur(white_rgb.astype(np.float32), (0, 0), sigmaX=sigma, sigmaY=sigma)
    c = center_crop(sm, center).reshape(-1, 3).mean(axis=0)
    return np.maximum(sm / c, 0.05).astype(np.float64)


def _detection_image(linear_rgb):
    import cv2
    img = np.nan_to_num(linear_rgb, nan=0.0, posinf=0.0, neginf=0.0)
    img = np.clip(img / max(np.percentile(img, 99), 1e-6), 0, 1)
    return cv2.cvtColor((img ** (1 / 2.2) * 255).astype(np.uint8), cv2.COLOR_RGB2BGR)


def _detect_chart_box(linear_rgb):
    """Four chart corners from cv2.mcc (OpenCV 5 API, with a 4.x fallback)."""
    import cv2
    img = _detection_image(linear_rgb)
    det = cv2.mcc.CCheckerDetector.create()
    try:
        det.setColorChartType(cv2.mcc.MCC24)
        found = det.process(img, 1)
    except (AttributeError, cv2.error, TypeError):
        found = det.process(img, cv2.mcc.MCC24, 1)
    if not found:
        raise RuntimeError("cv2.mcc did not find a ColorChecker in this frame")
    return np.asarray(det.getBestColorChecker().getBox(), np.float32).reshape(4, 2)


def neutral_row_score(row_rgb):
    """How much a candidate row looks like patches 19-24: equal chromaticity across
    the row and strictly decreasing brightness from white to black. Lower = better."""
    rgb = np.maximum(np.asarray(row_rgb, float), 1e-9)
    chroma = np.std(np.log(rgb[:, 0] / rgb[:, 1])) + np.std(np.log(rgb[:, 2] / rgb[:, 1]))
    g = rgb[:, 1]
    monotone_penalty = 10.0 * np.sum(np.diff(g) >= 0)
    return float(chroma + monotone_penalty)


def sample_colorchecker(linear_rgb, patch_fraction=0.5, corners=None):
    """Locate the chart, sample the middle `patch_fraction` of each of the 24 cells,
    and return the means in standard 1..24 order (row 4 = white..black).

    The orientation is not assumed. The grid is sampled in the detector's own
    frame, then each of the 8 rotations/reflections is tried and the one whose
    bottom row is neutral and runs white -> black is kept. Returns (means (24,3),
    boxes [(x, y, w, h)] in standard order, orientation score)."""
    import cv2
    box = _detect_chart_box(linear_rgb) if corners is None else np.asarray(corners, np.float32)
    s, d = box.sum(axis=1), np.diff(box, axis=1).ravel()
    tl, br, tr, bl = box[np.argmin(s)], box[np.argmax(s)], box[np.argmin(d)], box[np.argmax(d)]
    quad = np.array([tl, tr, br, bl], np.float32)
    width = 0.5 * (np.linalg.norm(tr - tl) + np.linalg.norm(br - bl))
    height = 0.5 * (np.linalg.norm(bl - tl) + np.linalg.norm(br - tr))
    ncol, nrow = (6, 4) if width >= height else (4, 6)
    H = cv2.getPerspectiveTransform(
        np.array([[0, 0], [ncol, 0], [ncol, nrow], [0, nrow]], np.float32), quad)

    h, w = linear_rgb.shape[:2]
    grid = np.zeros((nrow, ncol, 3))
    gboxes = np.empty((nrow, ncol), dtype=object)
    for r in range(nrow):
        for c in range(ncol):
            cell = cv2.perspectiveTransform(
                np.array([[c, r], [c + 1, r], [c + 1, r + 1], [c, r + 1]], np.float32).reshape(-1, 1, 2), H
            ).reshape(-1, 2)
            ctr = cell.mean(axis=0)
            inner = ctr + (cell - ctr) * patch_fraction
            x1, x2 = max(0, int(np.floor(inner[:, 0].min()))), min(w, int(np.ceil(inner[:, 0].max())))
            y1, y2 = max(0, int(np.floor(inner[:, 1].min()))), min(h, int(np.ceil(inner[:, 1].max())))
            grid[r, c] = linear_rgb[y1:y2, x1:x2].reshape(-1, 3).mean(axis=0)
            gboxes[r, c] = (x1, y1, x2 - x1, y2 - y1)

    best = None
    for flip in (False, True):
        g0 = grid[:, ::-1] if flip else grid
        b0 = gboxes[:, ::-1] if flip else gboxes
        for k in range(4):
            g, b = np.rot90(g0, k), np.rot90(b0, k)
            if g.shape[:2] != (4, 6):
                continue
            sc = neutral_row_score(g[3])
            if best is None or sc < best[0]:
                best = (sc, g, b)
    sc, g, b = best
    return g.reshape(24, 3), list(b.reshape(24)), sc


def white_balance_gains(patch_means, neutral_index=20):
    """Gains (R, G, B), normalized to green, that make one neutral patch equal in all
    three channels. Default: patch 21 (neutral 6.5), unclipped mid grey."""
    p = patch_means[neutral_index]
    return np.array([p[1] / p[0], 1.0, p[1] / p[2]])


def fit_ccm(balanced_rgb, ref_XYZ):
    """3x3 matrix M (XYZ = M @ rgb) minimizing squared XYZ error over all 24 patches."""
    M, *_ = np.linalg.lstsq(balanced_rgb, ref_XYZ, rcond=None)
    return M.T


def delta_e00(XYZ_meas, XYZ_ref, white_XYZ, legacy_e04=False):
    """CIEDE2000 between measured and reference XYZ, both converted to Lab against the
    same reference white (the measured-chart white patch, published value).

    colour.XYZ_to_Lab takes the white as xy chromaticity and assumes white Y = 1, so
    both XYZ sets are divided by the white's Y and the white is passed as xy.
    legacy_e04=True reproduces Exercise 4, which passed the white's XYZ triple where
    xy is expected (colour then reads it as xyY); kept only to show the difference."""
    import colour
    white_XYZ = np.asarray(white_XYZ, float)
    if legacy_e04:
        lab_m = colour.XYZ_to_Lab(XYZ_meas, illuminant=white_XYZ)
        lab_r = colour.XYZ_to_Lab(XYZ_ref, illuminant=white_XYZ)
    else:
        xy = colour.XYZ_to_xy(white_XYZ)
        lab_m = colour.XYZ_to_Lab(XYZ_meas / white_XYZ[1], illuminant=xy)
        lab_r = colour.XYZ_to_Lab(XYZ_ref / white_XYZ[1], illuminant=xy)
    return colour.delta_E(lab_m, lab_r, method="CIE 2000")


def color_errors(balanced_rgb, ref_XYZ, M=None, white_index=18, legacy_e04=False):
    """Per-patch CIEDE2000 before any matrix (balanced RGB treated as linear sRGB,
    scaled so the white patch matches its published Y) and after the CCM M."""
    import colour
    srgb_to_xyz = colour.RGB_COLOURSPACES["sRGB"].matrix_RGB_to_XYZ
    white = ref_XYZ[white_index]
    naive = balanced_rgb @ srgb_to_xyz.T
    naive = naive * (white[1] / naive[white_index, 1])
    out = {"dE_before": delta_e00(naive, ref_XYZ, white, legacy_e04)}
    if M is not None:
        out["dE_after"] = delta_e00(balanced_rgb @ M.T, ref_XYZ, white, legacy_e04)
    return out


def column_angles_deg(M1, M2):
    """Angle between corresponding columns of two colour matrices (directions)."""
    out = []
    for j in range(3):
        a, b = M1[:, j], M2[:, j]
        cs = np.clip(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)), -1, 1)
        out.append(float(np.degrees(np.arccos(cs))))
    return out


# =============================================================================
# 7. results.json helpers
# =============================================================================
def vu(value, unc, nd=4):
    """[value, uncertainty] rounded, or None when the value was not measured.
    An uncertainty that could not be estimated is written as null, not invented."""
    if value is None or not np.isfinite(value):
        return None
    u = None if unc is None or not np.isfinite(unc) else round(float(unc), nd)
    return [round(float(value), nd), u]


def to_jsonable(o):
    if isinstance(o, dict):
        return {k: to_jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [to_jsonable(v) for v in o]
    if isinstance(o, np.ndarray):
        return to_jsonable(o.tolist())
    if isinstance(o, (np.floating, float)):
        return None if not np.isfinite(o) else float(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, Path):
        return o.name
    return o


RESULTS_KEYS = [
    "_README", "camera", "capture_app", "cfa_pattern", "raw_width_px", "raw_height_px",
    "binned_from_higher_resolution_sensor", "focal_length_px", "focal_length_mm",
    "principal_point_x_px", "principal_point_y_px", "distortion_k1", "distortion_k2",
    "distortion_p1", "distortion_p2", "reprojection_rms_px", "n_calibration_images_used",
    "checkerboard_square_mm_measured", "mtf50_center_cy_per_px", "mtf50_corner_mean_cy_per_px",
    "mtf50_corner_worst_cy_per_px", "conversion_gain_dn_per_e", "read_noise_e",
    "dark_current_e_per_s", "iso_of_noise_measurement", "black_level_dn", "white_level_dn",
    "vendor_noiseprofile_present", "dynamic_range_stops", "dynamic_range_criterion",
    "delta_e_metric", "colorchecker_reference_set", "delta_e_mean_before_ccm",
    "delta_e_mean_after_ccm", "delta_e_worst_after_ccm",
]
