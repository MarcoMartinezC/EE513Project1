# EE 513 Project 1: Characterize Your Camera — Nikon Z50

**Author:** Marco Martinez Corral (`marcom@pdx.edu`) · **Course:** EE 513  
**Camera:** Nikon Z50 (DX CMOS, 14-bit NEF) with NIKKOR Z DX 16-50mm f/3.5-6.3 VR

See [`REVISION.md`](REVISION.md) for what changed after grading and how to check it.

Every number in `results.json` and in the datasheet is computed from the raw captures by `project1.ipynb`. No result is typed in, cached or pinned. If the captures are missing, the notebook stops. If a measurement could not be made, it is written as `null` and the reason is given in `results.json` → `_notes`.

## Problem

Characterize a Nikon Z50 as a measuring instrument from its raw files: lens geometry and distortion, spatial resolution (MTF), the sensor noise model (gain, read noise, dark current, dynamic range) and colour accuracy, each with an uncertainty, and publish the result as a datasheet and `results.json`.

## Method

| Quantity | Captures | Method |
| --- | --- | --- |
| Intrinsics, distortion | 24 checkerboard JPEGs | `findChessboardCorners` + `cornerSubPix`, `calibrateCameraExtended`, k3 fixed; uncertainties from the Jacobian |
| MTF50 | 5 slanted-edge NEFs | ISO 12233-style slanted edge on one Bayer green site; spread over repeated captures |
| Gain, read noise | 11 flat-field pairs, ISO 100 | photon transfer: ½ Var(A − B) vs mean, line fit below 70 % of full scale; fit covariance |
| Dark current, black level, read noise | 20 dark frames, pairs at 10 exposure times | mean above black vs time; read noise from ½ Var(A − B) of dark pairs |
| Dynamic range | — | full well / read noise (SNR = 1), also SNR = 10 |
| Colour accuracy | 3 ColorCheckers + white sheet per illuminant | quarter-resolution raw, flat-field, white balance on patch 21, 3 × 3 CCM, CIEDE2000; spread over 3 charts |

## Results

Filled in from `results.json` by `make_datasheet.py`. Full datasheet: `Nikon Z50 datasheet.pdf`.

<!-- RESULTS:START -->
| Quantity (`results.json` key) | Value ± 1σ | Unit |
| --- | --- | --- |
| `focal_length_px` | 12265.4 ± 26.77 | px |
| `focal_length_mm` | 51.77 ± 0.11 | mm |
| `principal_point_x_px` | 2754.38 ± 32.94 | px |
| `principal_point_y_px` | 1967.46 ± 24.88 | px |
| `distortion_k1` | 0.0995 ± 0.0243 |  |
| `distortion_k2` | -0.8586 ± 0.7454 |  |
| `distortion_p1` | -0.00017 ± 0.00081 |  |
| `distortion_p2` | 0.00309 ± 0.00118 |  |
| `reprojection_rms_px` | 2.4058 ± 0.2436 | px |
| `checkerboard_square_mm_measured` | 19.9 ± 0.1 |  |
| `mtf50_center_cy_per_px` | 0.1187 ± 0.0074 | cy/px |
| `mtf50_corner_mean_cy_per_px` | not measured | cy/px |
| `mtf50_corner_worst_cy_per_px` | not measured | cy/px |
| `conversion_gain_dn_per_e` | 0.2811 ± 0.0041 | DN/e⁻ |
| `read_noise_e` | 4.99 ± 0.13 | e⁻ |
| `dark_current_e_per_s` | 0.3107 ± 0.1009 | e⁻/s |
| `black_level_dn` | 1008.26 ± 0.01 | DN |
| `dynamic_range_stops` | 13.42 ± 0.04 | stops |
| `delta_e_mean_before_ccm` | 11.34 ± 0.13 |  |
| `delta_e_mean_after_ccm` | 2.96 ± 0.09 |  |
| `delta_e_worst_after_ccm` | 6.42 ± 0.16 |  |
<!-- RESULTS:END -->

## Reproduce (one command)

The environment is the EE 513 course environment: `pyproject.toml` and `uv.lock` in this repository are the course files, unchanged (Python 3.12, OpenCV 5.0 contrib, rawpy, colour-science, pytest, JupyterLab).

```bash
uv run python reproduce.py
```

`uv run` builds the locked environment on first use, then runs the pipeline. Already inside the course environment? `python reproduce.py` does the same. Without uv: `pip install -r requirements.txt`, then `python reproduce.py`.

`reproduce.py` does four things:
1. Downloads the captures if `data/` is empty (`scripts/fetch_data.py`, about 2 GB, SHA-256 checked).
2. Runs `project1.ipynb` top to bottom.
3. Runs `pytest test_characterization.py`.
4. Runs `make_datasheet.py`, which writes `datasheet.pdf`, `statement.pdf` and the results table above.

*Restart & Run All* writes `results.json`, `results_extra.json` and `figures/*.png`. To use captures stored somewhere other than `data/`, set `EE513_DATA=/path/to/folder`. That folder needs the subfolders `calibration/`, `edges/`, `flats/`, `darks/` and `color/`.

## Repository contents

| File | Purpose |
| --- | --- |
| `project1.ipynb` | Runs every measurement on the captures and writes `results.json` |
| `camchar.py` | All measurement code: raw/EXIF I/O, calibration, slanted-edge MTF, photon transfer, dark frames, dynamic range, ColorChecker sampling, CCM, CIEDE2000 |
| `test_characterization.py` | pytest suite that runs `camchar.py` on synthetic inputs with known answers |
| `tests/make_synthetic_dataset.py` | Builds a complete fake capture set (known gain, read noise, dark current, blur) so the whole notebook can run without the real files |
| `scripts/fetch_data.py` | Downloads and verifies the captures listed in `data_manifest.json` |
| `scripts/make_data_bundle.py` | Run once by the author to package the captures as release assets and write `data_manifest.json` |
| `reproduce.py` | One-command reproduction |
| `pyproject.toml`, `uv.lock` | EE 513 course environment (unchanged course files) |
| `make_datasheet.py` | Builds `datasheet.pdf` (2–4 pages) and `statement.pdf` (one page), and fills the README results table |
| `datasheet_statement.md` | Text of the one-page decisions-and-verification statement |
| `published_figures.json` | Nikon and independent published figures the datasheet compares against, with sources |
| `results.json` | Template keys, each `[value, uncertainty]` or `null` |
| `calibration/` | Written by the notebook for Project 2: `project1_calibration.json` (black/saturation, noise model, white balance, CCM incl. camera→sRGB) and `flat_field_*.npy` shading maps |

## Data

The captures are too large for git, so they are published as assets of the [`data-v1` release](https://github.com/MarcoMartinezC/EE513Project1/releases/tag/data-v1). `data_manifest.json` lists every file with its SHA-256.

| Series | Files | Source exercise |
| --- | --- | --- |
| `calibration/` | 24 checkerboard JPEGs, DSC_1187–1210 | E01/E02 |
| `edges/` | 5 slanted-edge NEFs, DSC_1211–1215 | E02 |
| `flats/` | 11 flat-field pairs, DSC_1350–1371, ISO 100 | E03 (third capture set) |
| `darks/` | 20 dark frames, pairs at 10 exposure times (0.025–3 s), ISO 100 | E03 |
| `color/` | 4 rounds × (3 ColorCheckers + white sheet), DSC_1404–1415, 1420–1423, ISO 400 | E04 |

## Changes since the graded submission

- Every typed-in fallback ("cached Assignment measurements") is removed. The PTC fit is no longer overwritten with pinned values. Dark current is fitted rather than set to 0. The per-patch ΔE array is no longer rescaled to a target mean.
- The noise section measures the same pairs and patch as Exercise 3: green site, 128 × 128, DSC_1350–1371, and the dark frames from Exercise 3.
- The MTF section measures the Exercise 2 edge captures and plots the measured ESF, LSF and MTF curves. No corner edges were photographed, so the corner entries are `null`.
- In geometry, k3 is fixed (`cv2.CALIB_FIX_K3`). The focal length in mm is f<sub>px</sub> × pixel pitch and is compared with the 50 mm EXIF value. The undistorted image is included.
- In colour, CIEDE2000 now uses the white point correctly (Exercise 4 passed XYZ where xy is expected). The patch order is detected rather than assumed.
- The untested verification script uploaded with the submission is replaced by `test_characterization.py`. It tests the module the notebook uses, not a copy.
- The 23-page notebook export is replaced by a 2–4 page datasheet generated from `results.json`.
