# Project 1 revision: what changed and how to check it

This revision responds to the grading feedback on Project 1 (18/30). It changes the **code and documentation only**. No capture was retaken, edited or added. Every reported number is now computed from the same raw files used in Exercises 1–4.

---

## 1. Feedback and the corresponding change

| Feedback | What was wrong | What changed | Where |
| --- | --- | --- | --- |
| Reported numbers are not computed from the captures | Each section fell back to typed "cached" values when files were not found | Fallbacks removed. If a capture folder is missing, the notebook stops with an error. If a measurement fails, it is written as `null` and the reason goes into `results.json` → `_notes` | `project1.ipynb`, all sections |
| Noise cell overwrote its own fit | The PTC fit was replaced by pinned values | The fit result goes straight into `results.json`. A weighted fit and a single-frame fit are printed as cross-checks only | Section 3 |
| Dark current set to 0.0000 by hand | Not measured | Fitted from the 20 Exercise 3 dark frames (mean above black vs exposure time), converted to e⁻/s with the measured gain. A 95 % upper limit is printed. Outlier frames are flagged and listed, not removed silently | Section 4 |
| Colour cell rescaled the ΔE array to match 3.07 | The output was forced to a target | The rescaling is removed. ΔE is reported as computed, as the mean ± half-spread of the three charts, as in Exercise 4 | Section 6 |
| Values disagree with the exercises (E03: 39 DN first pair, no clipping at 3 s, K = 0.2811) | The submitted noise numbers did not come from the E03 data | The noise section now uses the same files and method as Exercise 3: DSC_1350–1371, one green site, central 128 × 128 patch, ½ Var(A − B), straight-line fit below 70 % of full scale. Clipping is measured per pair, not asserted | Section 3 |
| MTF50 cites DSC_1228, which E02 never measured; the MTF figure was Gaussian curves | The figure was synthetic | The MTF is measured on the Exercise 2 edge captures (DSC_1211–1215) in the Exercise 2 region. The figure shows the measured edge spread, line spread and MTF curves. No corner edges were photographed, so the corner MTF entries are `null` | Section 2 |
| Geometry: EXIF records 50.0 mm, not 41.0 | The focal length in mm was not computed | Focal length in mm = f<sub>px</sub> × pixel pitch (23.5 mm ÷ image width), printed beside the EXIF value read from the JPEGs | Section 1 |
| Report k3 or fix it with CALIB_FIX_K3 | k3 was neither reported nor fixed | `cv2.CALIB_FIX_K3` is used. The free-k3 solution is printed for comparison, and `_notes` records the distortion model | Section 1 |
| Include the undistorted image | Missing | Original and undistorted images are shown side by side and saved to `figures/geometry_undistort.png` | Section 1 |
| One taped zoom setting for geometry and MTF | Not checked | The notebook reads the lens and zoom state of every series from EXIF, checks each series is consistent, and adds a note when geometry and MTF used different zoom settings. This is a capture issue for future work; nothing was reshot | Section 0 |
| Datasheet should be 2–4 pages, not a 23-page export; summary table printed as raw Markdown | The notebook export was submitted as the datasheet | `make_datasheet.py` builds a 3–4 page datasheet (`datasheet.pdf`) from `results.json` and the figures, including a comparison with Nikon's and independent published figures, plus a separate one-page `statement.pdf`. Tables are real HTML tables | `make_datasheet.py` |
| README points to `Project1_Notebook.ipynb` and `test_characterization.py`, which aren't in the repository | Wrong file names; the test file was uploaded under a different name and never run | README rewritten. `test_characterization.py` now exists and is run. A test fails if the README names a file that is not in the repository | `README.md`, `test_characterization.py` |
| Put the raw files or a download link with the repository | Files were only on the author's laptop | The captures are published as GitHub Release assets with a SHA-256 manifest. `scripts/fetch_data.py` downloads and verifies them | `scripts/`, `data_manifest.json` |

---

## 2. How a number now gets into `results.json`

```
raw files (data/)  ->  camchar.py functions  ->  project1.ipynb variables  ->  results.json
                                                                           ->  results_extra.json, figures/
results.json + figures + datasheet_statement.md  ->  make_datasheet.py  ->  datasheet.pdf
```

- **`camchar.py`** holds all measurement code. The notebook calls these functions, and the test suite tests these same functions, not a copy of them. Before, the test file contained its own duplicate functions, so passing tests said nothing about the notebook.
- **`project1.ipynb`**: the cell that writes `results.json` only reads variables computed earlier in the notebook. There are no literal result values in it. The only typed-in numbers in the whole notebook are inputs that aren't camera measurements, all in the configuration cell:
  - the ruler measurement of the checkerboard square (19.9 ± 0.1 mm)
  - Nikon's sensor width (23.5 mm)
  - the edge region chosen in Exercise 2
  - which files belong to which colour round
- **`results.json`** also carries `_generated_by` (notebook name, timestamp and git commit) and `_notes`, which lists everything that was not measured or carries a caveat.

---

## 3. Evidence that the data was not modified

**What the code does to the captures.**
- The notebook only *reads* raw files: `rawpy.imread`, `tifffile`, `cv2.imread`, `PIL.Image.open`. It never writes to `data/`.
- `scripts/make_data_bundle.py` copies files with `shutil.copy2`, which keeps contents and timestamps, and skips any file that is already present. It never edits a file.
- The raw files themselves are not stored in git.

**What the SHA-256 manifest proves, and what it doesn't.** `data_manifest.json` records a SHA-256 hash of every capture and of every release zip. `scripts/fetch_data.py` refuses data whose hash doesn't match. This proves that what anyone downloads is byte-for-byte what was published. It cannot by itself prove the files were unchanged *before* publication, because no hashes were recorded during Exercises 1–4. That part is covered by the next three checks.

**Capture dates.** The capture time is recorded inside each file by the camera. To show every capture predates the Project 1 submission, run:

```bash
exiftool -T -FileName -DateTimeOriginal -r data/ | sort
```

**Same files as the exercises.** The file names and counts match the exercise notebooks:

| Series | Files | Count |
| --- | --- | --- |
| Calibration | converted_images | 24 JPEGs |
| Edges (E02) | DSC_1211–1215 | 5 |
| Flats (E03, third set) | DSC_1350–1371 | 22 |
| Darks (E03) | pairs at 10 exposure times | 20 |
| Colour charts (E04) | DSC_1404–1415, 1420–1423 | 16 |

**Same numbers as the exercises.** Where the method is unchanged, the computed values should reproduce the exercise results from the same files:
- the first flat pair's mean (~39 DN)
- no clipping in the 3 s pair
- the gain (E03: K = 0.2811 DN/e⁻)
- the colour-chart patch values

If they differ, section 4 lists every method change.

---

## 4. Method changes compared with the exercises

These are deliberate, and each is visible in the code and printed output.

1. **CIEDE2000 white point (bug fix).** Exercise 4 passed the white patch's XYZ to `colour.XYZ_to_Lab`, which expects xy chromaticity. The library then read [X, Y, Z] as [x, y, Y], a wrong white. The notebook now passes the correct white and prints the Exercise 4 value next to the corrected one for each chart, so the effect is visible.
2. **ColorChecker patch order** is detected, not assumed. All 8 rotations and mirrorings are tried, and the one whose bottom row is neutral and runs white → black is kept. This gives the same order Exercise 4 used, but now it is checked.
3. **Slanted-edge MTF** keeps the Exercise 2 region and the Bayer-site approach, with these changes:
   - edge location is refined in two passes, rejecting outlier rows
   - MTF50 is taken at the *first* crossing of 0.5
   - a missing crossing gives `NaN`, not 0
   - captures with an edge angle outside 1–20° are flagged
   - results are given in cycles per **sensor** pixel (green-site value ÷ 2), with the green-site value also recorded
   - the uncertainty is the standard deviation over the 5 repeated captures
4. **k3 fixed at zero** in the calibration, as the feedback suggested.
5. **Black level** is measured as the zero-exposure intercept of the dark-frame mean vs exposure time, rather than copied from the file. The file value is printed alongside.
6. **Read noise** is now measured directly from pairs of dark frames (½ Var(A − B), every pair up to 1 s), not taken from the PTC intercept as in Exercise 3. On this data the intercept depends on how the fit is weighted: 15.7 e⁻ unweighted, 5.9 e⁻ weighted. The direct dark-pair measurement gives 4.85 e⁻ from a single pair; the fixed code uses every pair up to 1 s. The intercept is still printed beside it. `READ_NOISE_SOURCE` switches back, and the dynamic range follows whichever is chosen.
7. **NoiseProfile check** looks for tag 51041 (0xC761), the DNG NoiseProfile tag. Exercise 3 checked 50933, which is a different tag.

---

## 5. Verification

**Unit tests.** `pytest test_characterization.py` runs 38 tests on synthetic inputs with known answers, using the functions the notebook uses:

| Area | What is checked |
| --- | --- |
| Bayer handling | All four CFA layouts are read from the file, not assumed |
| MTF50 | Matches the analytic Gaussian value within 3 % for blurs of 0.8–1.6 px, in all edge orientations, with noise; an unslanted edge is rejected |
| Photon transfer | Recovers gain within 3 % and read noise within 15 %; pair differencing beats single frames when PRNU is present; a negative intercept gives `NaN`, not 0 |
| Dark frames | Read noise from dark pairs ignores fixed-pattern noise; dark-current fit recovers the slope; outlier detection flags exactly the injected bad frame |
| Calibration | Recovers a known camera (fx within 1 %, k3 = 0 when fixed) |
| Colour | CCM is exact on linear mixing; CIEDE2000 reproduces the Sharma et al. (2005) published test pairs; patch order is recovered in all 8 orientations |
| Repository | README names only existing files; `results.json` has every template key and comes from the notebook |

**End-to-end run on synthetic data.** `tests/make_synthetic_dataset.py` writes a complete fake capture set with the same folder layout and file names as the real one, with known camera properties. Running the whole notebook on it recovered:

| Quantity | True | Recovered |
| --- | --- | --- |
| Conversion gain | 0.280 DN/e⁻ | 0.2799 |
| Read noise (dark pairs) | 6.0 e⁻ | 6.09 |
| Dark current | 0.30 e⁻/s | 0.293 |
| Focal length | 2400 px | 2400.3 |
| Principal point x | 812 px | 811.5 |
| MTF50 | 0.0937 cy/px | 0.0948 |

None of the synthetic outputs are in the repository. `results.json` and the figures come only from the real captures.

---

## 6. Still not measured

These are reported as not measured rather than filled in:

- **Corner MTF.** No slanted edges were photographed near the frame corners.
- **White level.** No flat pair reached saturation, so it is taken from the file metadata rather than measured.
- **Zoom setting.** Geometry, MTF, noise and colour were shot at different zoom settings, so their numbers describe different lens states.

These limits come from how the data was captured. They need new captures, and per the feedback nothing was reshot.

---

## 7. Files

| Change | Files |
| --- | --- |
| Added | `camchar.py`, `reproduce.py`, `make_datasheet.py`, `datasheet_statement.md`, `published_figures.json`, `pyproject.toml` and `uv.lock` (course environment), `scripts/fetch_data.py`, `scripts/make_data_bundle.py`, `tests/make_synthetic_dataset.py`, `requirements.txt`, `.gitignore`, `data_manifest.json`, `REVISION.md` |
| Rewritten | `project1.ipynb`, `README.md` |
| Replaced | `automated_verification_suite.py` (never run) by `test_characterization.py` |
| Regenerated by `reproduce.py` | `results.json`, `results_extra.json`, `figures/*.png`, `datasheet.pdf`, `statement.pdf`, README results table |
| Removed | `project1.pdf` (23-page export) |

---

## 8. How to re-check

```bash
git clone https://github.com/MarcoMartinezC/EE513Project1.git && cd EE513Project1
uv sync                                 # course environment from uv.lock
python scripts/fetch_data.py           # downloads and verifies every capture by SHA-256
jupyter nbconvert --execute --to notebook --inplace project1.ipynb   # Restart & Run All
git diff --stat results.json           # no changes, if the committed results came from this data
pytest test_characterization.py -v
```

---

## 9. Use of AI tools

The original project used Gemini, ChatGPT and Claude, as stated in the submission. This revision was made with Claude:

- moving the code into a tested module
- removing the typed-in values
- writing the data scripts, tests and datasheet generator
- drafting this document

I ran every step on the real captures and checked the results against my exercise notebooks before submitting.
