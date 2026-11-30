## Decisions and verification — Marco Martinez Corral, EE 513 Project 1

**Decided.** No measurement uses demosaiced data. The edge and the flat-field patches are read from one Bayer site, and the colour charts are collapsed 2 × 2 into [R, mean(G), B], because interpolation smooths noise and reshapes the edge profile. Gain comes from ½ Var(A − B) of flat pairs on a 128 × 128 central patch, which cancels PRNU, shading and paper texture. The checkerboard scale is the ruler-measured 19.9 mm square, not the nominal 20.0 mm. k3 is fixed at zero because all views share one long focal length.

**Rejected.** Single-frame variance for the PTC: it overstates the gain, and the notebook prints by how much. Demosaiced or JPEG data for any measurement. A free k3, which traded off against k1 and k2. Typed-in "cached" values: the submitted version fell back to them, and they are now removed.

**Failures found.**
- **First two flat-field sets.** They gave a gain above 1 DN/e⁻ and a variance-to-mean ratio rising to 8. Pressing the shutter by hand moved the camera between the two frames of each pair, so the texture of the flat did not cancel. I reshot them with a 2-second timer in a dark room, with the monitor behind a sheet of paper.
- **Calibration stalling.** Calibrating on 24 full-size JPEGs stalled for over 7 minutes. Finding corners on a half-size copy and refining them at full size fixed it.
- **ΔE white point (found in revision).** Exercise 4 gave `colour` the white patch as XYZ where it expects xy chromaticity. This is now corrected, and the old value is printed beside the new one.
- **Submitted results not computed (found in revision).** The submitted results were partly typed in, pinned or rescaled. Every number is now computed from the published captures, or reported as not measured.

**How I checked.** `test_characterization.py` (38 tests) runs the same functions the notebook uses on inputs with known answers:
- Gaussian edges with analytic MTF50 (within 3 %)
- Poisson–Gaussian flat pairs with PRNU (gain within 3 %)
- dark frames with fixed-pattern noise and an injected outlier
- a known synthetic camera (fx within 1 %)
- exact linear colour mixing
- the published Sharma (2005) CIEDE2000 test pairs
- chart patch order in all 8 orientations

A synthetic capture set run through the whole notebook recovered:
- gain 0.2799 (true 0.28)
- read noise 6.13 e⁻ from dark pairs (true 6.0)
- dark current 0.293 e⁻/s (true 0.30)
- MTF50 0.0948 (true 0.0937 cy/px)

On the real data, the noise and colour results were compared with my Exercise 3 and 4 notebooks, and the measured values with the published figures on the datasheet.

**AI tools.** Gemini and ChatGPT: understanding the OpenCV calibration notebooks and a code skeleton for the corner search. Claude: fixing the memory stall, and for this revision moving the code into a tested module, removing the typed-in values, writing the data scripts, tests and datasheet generator. I ran every step and checked it against my exercises.

**Still unsure.**
- The PTC is not a straight line: variance-to-mean falls from about 0.38 to 0.28 across the pairs. The gain therefore depends on the fit weighting (about 11 %), and the intercept-based read noise is unreliable, so read noise is taken directly from dark pairs. The brightest flat reached only a third of full scale.
- The checkerboard was not perfectly flat, which raises the reprojection error.
- Geometry, edges, noise and colour were shot at different zoom settings.
- No flat reached saturation, so the white level comes from the file.
- No edges were shot near the corners, so corner MTF is unmeasured.
- A spot on the lens shows in the left of every frame.
