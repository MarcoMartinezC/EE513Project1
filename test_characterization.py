"""
Verification suite for camchar.py, the module that project1.ipynb uses to compute
every reported number. Each test feeds a synthetic input with a known answer
through the same function the notebook calls on the real captures.

    pytest test_characterization.py -v
"""
import json
import math
import re
from pathlib import Path

import numpy as np
import pytest
from scipy.special import erf

import camchar as cc

HERE = Path(__file__).resolve().parent


# ---------------------------------------------------------------- Bayer helpers
@pytest.mark.parametrize("cfa", ["RGGB", "BGGR", "GRBG", "GBRG"])
def test_quarter_res_reads_cfa_from_file_not_assumed(cfa):
    """Constant R, G, B scene through each CFA layout -> same quarter-res RGB."""
    h, w = 8, 12
    true = {"R": 3000.0, "G": 2000.0, "B": 1000.0}
    black, white = 1000.0, 16383
    bayer = np.zeros((h, w), np.uint16)
    for k, ch in enumerate(cfa):
        r, c = divmod(k, 2)
        bayer[r::2, c::2] = black + true[ch]
    frame = cc.RawFrame(bayer, np.full(4, black), white, cfa)
    rgb = cc.quarter_res_rgb(frame)
    span = white - black
    assert rgb.shape == (h // 2, w // 2, 3)
    np.testing.assert_allclose(rgb[..., 0], true["R"] / span)
    np.testing.assert_allclose(rgb[..., 1], true["G"] / span)
    np.testing.assert_allclose(rgb[..., 2], true["B"] / span)


def test_cfa_string_from_rawpy_fields():
    assert cc.cfa_string(np.array([[0, 1], [3, 2]]), b"RGBG") == "RGGB"
    assert cc.cfa_string(np.array([[2, 3], [1, 0]]), b"RGBG") == "BGGR"


# ---------------------------------------------------------------- slanted edge
def synthetic_edge(sigma, angle_deg=5.0, size=160, horizontal=False, dark_right=False,
                   noise=0.0, seed=0):
    yy, xx = np.mgrid[0:size, 0:size].astype(float)
    if horizontal:
        xx, yy = yy, xx
    a = np.deg2rad(angle_deg)
    d = (xx - (size / 2 + np.tan(a) * (yy - size / 2))) * np.cos(a)
    img = 0.1 + 0.8 * 0.5 * (1 + erf(d / (np.sqrt(2) * sigma)))
    if dark_right:
        img = img[:, ::-1] if not horizontal else img[::-1, :]
    if noise:
        img = img + np.random.default_rng(seed).normal(0, noise, img.shape)
    return img


@pytest.mark.parametrize("sigma", [0.8, 1.0, 1.15, 1.6])
def test_mtf50_matches_gaussian_psf(sigma):
    res = cc.slanted_edge_mtf(synthetic_edge(sigma))
    expected = cc.gaussian_mtf50(sigma)
    assert res["ok"]
    assert abs(res["mtf50"] - expected) / expected < 0.03, (res["mtf50"], expected)


@pytest.mark.parametrize("horizontal,dark_right", [(True, False), (False, True), (True, True)])
def test_mtf_independent_of_edge_orientation(horizontal, dark_right):
    res = cc.slanted_edge_mtf(synthetic_edge(1.0, horizontal=horizontal, dark_right=dark_right))
    assert abs(res["mtf50"] - cc.gaussian_mtf50(1.0)) / cc.gaussian_mtf50(1.0) < 0.03
    assert abs(abs(res["angle_deg"]) - 5.0) < 0.3


def test_mtf_with_noise_stays_close():
    res = cc.slanted_edge_mtf(synthetic_edge(1.0, noise=0.01, seed=3))
    assert abs(res["mtf50"] - cc.gaussian_mtf50(1.0)) / cc.gaussian_mtf50(1.0) < 0.06


def test_mtf_flags_unslanted_edge():
    res = cc.slanted_edge_mtf(synthetic_edge(1.0, angle_deg=0.0))
    assert not res["ok"]


# ---------------------------------------------------------------- photon transfer
def simulate_pairs(gain, read_e, levels_e, prnu=0.02, shape=(128, 128), seed=513, black=1000.0):
    rng = np.random.default_rng(seed)
    prnu_map = 1.0 + prnu * rng.standard_normal(shape)
    out = []
    for e in levels_e:
        sig = e * prnu_map
        a = black + gain * (rng.poisson(sig) + rng.normal(0, read_e, shape))
        b = black + gain * (rng.poisson(sig) + rng.normal(0, read_e, shape))
        out.append(cc.flat_pair_stats(a, b, black, white=1e9))
    return out


@pytest.mark.parametrize("weighted", [False, True])
def test_ptc_recovers_gain_and_read_noise(weighted):
    g, r = 0.28, 8.0
    st = simulate_pairs(g, r, np.geomspace(20, 15000, 12))
    fit = cc.fit_ptc([s["mean_dn"] for s in st], [s["var_pair_dn2"] for s in st], weighted=weighted)
    assert abs(fit["gain"] - g) / g < 0.03
    assert abs(fit["read_noise_e"] - r) / r < 0.15
    assert fit["read_noise_e_unc"] > 0


def test_single_frame_variance_is_biased_by_prnu():
    """Pair differencing removes fixed pattern; a single frame does not."""
    st = simulate_pairs(0.28, 8.0, np.geomspace(500, 15000, 8), prnu=0.03)
    mu = [s["mean_dn"] for s in st]
    g_pair = cc.fit_ptc(mu, [s["var_pair_dn2"] for s in st])["gain"]
    g_single = cc.fit_ptc(mu, [s["var_single_dn2"] for s in st])["gain"]
    assert g_single > 1.5 * g_pair


def test_ptc_negative_intercept_reports_nan_not_zero():
    mu = np.array([100, 200, 400, 800.0])
    fit = cc.fit_ptc(mu, 0.3 * mu - 20.0 + np.array([0.1, -0.1, 0.1, -0.1]))
    assert math.isnan(fit["read_noise_e"])


def test_read_noise_from_dark_pairs_ignores_fixed_pattern():
    rng = np.random.default_rng(1)
    fpn = 5.0 * rng.standard_normal((256, 256))
    sigma = 2.5
    planes = [1008 + fpn + rng.normal(0, sigma, fpn.shape) for _ in range(6)]
    s, s_unc, per = cc.read_noise_from_dark_pairs(planes)
    assert abs(s - sigma) / sigma < 0.02
    assert len(per) == 3


def test_dark_current_fit_and_outlier_flag():
    t = np.repeat([0.025, 0.2, 1.0, 3.0], 5)
    rng = np.random.default_rng(2)
    y = 0.15 * t + 0.02 + rng.normal(0, 0.01, t.size)
    y[6] -= 0.5                                   # one bad frame
    mask = cc.theil_sen_outliers(t, y)
    assert mask[6] and mask.sum() == 1
    fit = cc.fit_dark_current(t[~mask], y[~mask], gain=0.3, gain_unc=0.003)
    assert abs(fit["dark_current_e_s"] - 0.5) < 0.05
    assert fit["significant"]


def test_snr_threshold_and_dynamic_range():
    r = 6.0
    s10 = cc.snr_threshold_signal_e(r, 10.0)
    assert abs(s10 / math.sqrt(s10 + r * r) - 10.0) < 1e-9
    dr = cc.dynamic_range(15375, 0.4, 0.004, r, 0.3)
    assert abs(dr["dr_snr1_stops"] - math.log2(15375 / 0.4 / r)) < 1e-12
    assert dr["dr_snr10_stops"] < dr["dr_snr1_stops"]


# ---------------------------------------------------------------- geometry
def test_calibration_recovers_known_camera():
    cv2 = pytest.importorskip("cv2")
    K = np.array([[3000.0, 0, 960], [0, 3000.0, 640], [0, 0, 1]])
    dist = np.array([-0.08, 0.05, 0.0, 0.0, 0.0])
    objp = cc.checkerboard_object_points((9, 6), 20.0)
    rng = np.random.default_rng(4)
    obj_pts, img_pts = [], []
    for i in range(15):
        rvec = rng.uniform(-0.45, 0.45, 3)
        tvec = np.array([rng.uniform(-60, 60), rng.uniform(-40, 40), rng.uniform(450, 700)])
        tvec[:2] -= objp[:, :2].mean(axis=0)
        p, _ = cv2.projectPoints(objp, rvec, tvec, K, dist)
        img_pts.append((p + rng.normal(0, 0.05, p.shape)).astype(np.float32))
        obj_pts.append(objp)
    cal = cc.calibrate(obj_pts, img_pts, (1920, 1280), flags=cv2.CALIB_FIX_K3)
    assert abs(cal["fx"] - 3000) / 3000 < 0.01
    assert abs(cal["cx"] - 960) < 15
    assert abs(cal["k1"] - (-0.08)) < 0.02
    assert cal["k3"] == 0.0
    assert cal["rms"] < 0.2


# ---------------------------------------------------------------- colour
def test_ccm_exact_on_linear_mixing():
    rng = np.random.default_rng(5)
    ref = rng.uniform(0.05, 0.9, (24, 3))
    mix = np.array([[0.8, 0.15, 0.05], [0.1, 0.85, 0.05], [0.05, 0.15, 0.8]])
    cam = ref @ np.linalg.inv(mix).T
    M = cc.fit_ccm(cam, ref)
    np.testing.assert_allclose(cam @ M.T, ref, atol=1e-10)


@pytest.mark.parametrize("lab1,lab2,expected", [
    # Sharma, Wu & Dalal (2005) CIEDE2000 test data, pairs 1, 7 and 17
    ((50.0, 2.6772, -79.7751), (50.0, 0.0, -82.7485), 2.0425),
    ((50.0, 0.0, 0.0), (50.0, -1.0, 2.0), 2.3669),
    ((50.0, 2.5, 0.0), (73.0, 25.0, -18.0), 27.1492),
])
def test_ciede2000_matches_published_test_pairs(lab1, lab2, expected):
    colour = pytest.importorskip("colour")
    got = colour.delta_E(np.array(lab1), np.array(lab2), method="CIE 2000")
    assert abs(got - expected) < 1e-4


def test_delta_e00_zero_for_identical_and_white_is_L100():
    colour = pytest.importorskip("colour")
    ref = cc.reference_xyz()
    assert np.allclose(cc.delta_e00(ref, ref, ref[18]), 0.0)
    xy = colour.XYZ_to_xy(ref[18])
    L = colour.XYZ_to_Lab(ref[18] / ref[18][1], illuminant=xy)[0]
    assert abs(L - 100.0) < 1e-6


def render_chart(patch_rgb_std, k_rot, flip, cell=40, margin=60):
    """Draw the 4x6 standard layout rotated/flipped into an image; return the image
    and the four outer corners of the patch grid."""
    grid = patch_rgb_std.reshape(4, 6, 3)
    if flip:
        grid = grid[:, ::-1]
    grid = np.rot90(grid, k_rot)
    nr, nc = grid.shape[:2]
    img = np.full((nr * cell + 2 * margin, nc * cell + 2 * margin, 3), 0.002)
    for r in range(nr):
        for c in range(nc):
            img[margin + r * cell: margin + (r + 1) * cell, margin + c * cell: margin + (c + 1) * cell] = grid[r, c]
    x0, y0, x1, y1 = margin, margin, margin + nc * cell, margin + nr * cell
    return img, np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], np.float32)


@pytest.mark.parametrize("k_rot", [0, 1, 2, 3])
@pytest.mark.parametrize("flip", [False, True])
def test_patch_order_recovered_in_any_orientation(k_rot, flip):
    pytest.importorskip("cv2")
    colour = pytest.importorskip("colour")
    ref = cc.reference_xyz()
    rgb = np.clip(colour.XYZ_to_RGB(ref, "sRGB", apply_cctf_encoding=False), 1e-4, None) * 0.05
    rgb[18:] *= np.array([1.3, 1.0, 0.7])            # a warm illuminant on the neutrals
    img, corners = render_chart(rgb, k_rot, flip)
    means, boxes, score = cc.sample_colorchecker(img, corners=corners)
    np.testing.assert_allclose(means, rgb, rtol=1e-6, atol=1e-9)


def test_white_balance_makes_reference_neutral_equal():
    p = np.random.default_rng(6).uniform(0.01, 0.05, (24, 3))
    g = cc.white_balance_gains(p)
    bal = p * g
    assert np.allclose(bal[20], bal[20, 1])
    assert g[1] == 1.0


# ---------------------------------------------------------------- repository checks
def test_readme_only_references_files_that_exist():
    """The README must not point at files that are not in the repository."""
    text = (HERE / "README.md").read_text()
    names = set(re.findall(r"[\w./-]+\.(?:py|ipynb|json|md|txt)\b", text))
    missing = [n for n in names if not (HERE / n).exists() and not n.startswith(("data/", "figures/", "datasheet"))
               and n not in {"results.json", "results_extra.json", "project1_calibration.json"}]
    assert not missing, f"README mentions missing files: {missing}"


def test_results_json_complete_if_present():
    """After Restart & Run All: every template key present; every measured entry
    is [value, uncertainty]; provenance shows it came from the notebook."""
    path = HERE / "results.json"
    if not path.exists():
        pytest.skip("results.json not generated yet (run the notebook)")
    r = json.loads(path.read_text())
    for k in cc.RESULTS_KEYS:
        assert k in r, f"missing key {k}"
    for k, v in r.items():
        if isinstance(v, list) and not k.startswith("_"):
            assert len(v) == 2 and isinstance(v[0], (int, float)), (k, v)
    assert r.get("_generated_by", "").startswith("project1.ipynb")
