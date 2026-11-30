"""
Build the 2-4 page datasheet from the notebook's outputs.

    python make_datasheet.py            # -> datasheet.html (+ datasheet.pdf if Chrome is found)

Every number comes from results.json / results_extra.json, which project1.ipynb
writes on Restart & Run All. Prose lives in datasheet_statement.md.
"""
import base64
import html
import math
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
R = json.loads((ROOT / "results.json").read_text())
X = json.loads((ROOT / "results_extra.json").read_text())


def n(x, nd=2, comma=False):
    """Format a number from the results files; missing values print as n/a instead of crashing."""
    if x is None:
        return "n/a"
    return f"{x:,.{nd}f}" if comma else f"{x:.{nd}f}"


def pm(key, nd=None, unit=""):
    v = R.get(key)
    if v is None:
        return "<em>not measured</em>"
    val, unc = v
    fmt = (lambda x: f"{x:.{nd}f}") if nd is not None else (lambda x: f"{x:g}")
    u = "" if unc is None else f" ± {fmt(unc)}"
    return f"{fmt(val)}{u}{(' ' + unit) if unit else ''}"


def img(name, width="100%"):
    p = ROOT / "figures" / f"{name}.png"
    if not p.exists():
        return f"<p><em>figure {name} missing — run the notebook</em></p>"
    b64 = base64.b64encode(p.read_bytes()).decode()
    return f'<img src="data:image/png;base64,{b64}" style="width:{width}">'


def md_to_html(text):
    """Minimal Markdown: ## headings, - bullets, 1. lists, **bold**, *italic*, `code`, paragraphs."""
    out, para, lst = [], [], None

    def inline(s):
        s = html.escape(s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"\*(.+?)\*", r"<i>\1</i>", s)
        return re.sub(r"`(.+?)`", r"<code>\1</code>", s)

    def flush():
        nonlocal para, lst
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para = []
        if lst:
            tag, items = lst
            out.append(f"<{tag}>" + "".join(f"<li>{inline(i)}</li>" for i in items) + f"</{tag}>")
            lst = None

    for line in text.splitlines():
        s = line.strip()
        m_ul, m_ol = re.match(r"^- (.*)", s), re.match(r"^\d+\. (.*)", s)
        if s.startswith("## "):
            flush(); out.append(f"<h2>{inline(s[3:])}</h2>")
        elif m_ul or m_ol:
            tag = "ul" if m_ul else "ol"
            if para:
                flush()
            if lst is None or lst[0] != tag:
                flush(); lst = (tag, [])
            lst[1].append((m_ul or m_ol).group(1))
        elif not s:
            flush()
        elif lst is not None:
            lst[1][-1] += " " + s
        else:
            para.append(s)
    flush()
    return "\n".join(out)


g = X["geometry"]
dr = X.get("dynamic_range") or {}
dk = X["dark"]
col = X["color"]
ptc = X["ptc"]

rows = [
    ("Camera", html.escape(R["camera"]), "", "EXIF"),
    ("Raw format", f"{R['raw_width_px']} × {R['raw_height_px']}, {R['cfa_pattern']}", "px", html.escape(R["capture_app"])),
    ("Focal length", pm("focal_length_px", 1), "px",
     f"calibrateCameraExtended, {R['n_calibration_images_used']} of {g['n_images']} views, k3 fixed"),
    ("Focal length", pm("focal_length_mm", 2), "mm",
     f"f<sub>px</sub> × pitch {n(g['pixel_pitch_um'], 3)} µm; EXIF {g['f_exif_mm']} mm (close focus)"),
    ("Principal point", f"({pm('principal_point_x_px', 1)}, {pm('principal_point_y_px', 1)})", "px",
     f"image centre ({g['image_size'][0]/2:.0f}, {g['image_size'][1]/2:.0f})"),
    ("Radial distortion k1, k2", f"{pm('distortion_k1', 4)}, {pm('distortion_k2', 4)}", "", "k3 = 0 fixed"),
    ("Tangential p1, p2", f"{pm('distortion_p1', 5)}, {pm('distortion_p2', 5)}", "", ""),
    ("Reprojection error", pm("reprojection_rms_px", 3), "px RMS", f"square {pm('checkerboard_square_mm_measured', 1)} mm (ruler)"),
    ("MTF50, centre", pm("mtf50_center_cy_per_px", 4), "cy/px", "slanted edge, one green site, spread over repeats"),
    ("MTF50, corners (mean / worst)", f"{pm('mtf50_corner_mean_cy_per_px', 4)} / {pm('mtf50_corner_worst_cy_per_px', 4)}", "cy/px",
     "no corner edge captures" if R["mtf50_corner_mean_cy_per_px"] is None else ""),
    ("Conversion gain", pm("conversion_gain_dn_per_e", 4), "DN/e⁻",
     f"PTC, {sum(ptc['used'])} pairs, ISO {R['iso_of_noise_measurement']}, {ptc['plane']} {ptc['patch']}² patch"),
    ("Read noise", pm("read_noise_e", 2), "e⁻",
     ("½ Var(A − B) of dark pairs up to 1 s; " + (f"PTC intercept gives {n(ptc['fit']['read_noise_e'], 1)} ± {n(ptc['fit']['read_noise_e_unc'], 1)} e⁻ (curved PTC, not used)"
      if dk['read_noise_source'] == 'dark_pairs' else f"dark pairs give {n(dk['read_noise_dark_pairs_e'][0], 2)} ± {n(dk['read_noise_dark_pairs_e'][1], 2)} e⁻"))),
    ("Dark current", pm("dark_current_e_per_s", 3), "e⁻/s",
     f"{len(dk['t_s'])} dark frames to {max(dk['t_s']):g} s; 95 % upper limit {n(dk['fit']['upper95_e_s'], 2)} e⁻/s"),
    ("Black / white level", f"{pm('black_level_dn', 2)} / {R['white_level_dn']}", "DN", "black: dark-frame mean extrapolated to 0 s; white from file"),
    ("Full well", f"{n(dr['full_well_e'], 0)} ± {n(dr['full_well_unc_e'], 0)}" if dr else "<em>n/a</em>", "e⁻", "(white − black) / gain"),
    ("Dynamic range", pm("dynamic_range_stops", 2), "stops",
     f"SNR = 1; at SNR = 10: {n(dr['dr_snr10_stops'], 2)} ± {n(dr['dr_snr10_unc'], 2)}" if dr else ""),
    ("ΔE<sub>00</sub> before CCM (mean)", pm("delta_e_mean_before_ccm", 2), "", f"white-balanced RAW as sRGB; 3 charts, {col['round']}"),
    ("ΔE<sub>00</sub> after CCM (mean)", pm("delta_e_mean_after_ccm", 2), "", "3 × 3 least squares; ± half-spread of 3 charts"),
    ("ΔE<sub>00</sub> after CCM (worst)", pm("delta_e_worst_after_ccm", 2), "", "worst patch: " + ", ".join(sorted({c['worst_patch'] for c in col['charts'].values()}))),
]
P = json.loads((ROOT / "published_figures.json").read_text())
cmp_rows = []
bits = R["white_level_dn"].bit_length()
cmp_rows.append(("Raw bit depth", f"{P['raw_bit_depth']['value']} bit", f"{bits} bit (white level {R['white_level_dn']})",
                 "match" if bits == P['raw_bit_depth']['value'] else "differs", P['raw_bit_depth']))
dw = R["raw_width_px"] - P["image_width_px"]["value"]; dh = R["raw_height_px"] - P["image_height_px"]["value"]
cmp_rows.append(("Image size", f"{P['image_width_px']['value']} × {P['image_height_px']['value']}",
                 f"{R['raw_width_px']} × {R['raw_height_px']} raw",
                 f"raw keeps {dw} × {dh} border pixels that the camera crops from its JPEGs", P['image_width_px']))
if R.get("focal_length_mm"):
    fm, fu = R["focal_length_mm"]; fe = g["f_exif_mm"]
    m = fm / fe - 1
    dist = f"; thin lens: board ≈ {n(fe * (1 + 1 / m) / 1000, 2)} m away" if m > 0 else ""
    cmp_rows.append(("Focal length", f"{fe} mm (EXIF)", f"{n(fm, 2)} ± {n(fu, 2)} mm",
                     f"{100 * m:+.1f} %: focused closer than infinity, so the image distance exceeds f{dist}",
                     {"source": "EXIF FocalLength of the calibration JPEGs", "kind": "camera"}))
if dr:
    fw, fwu = dr["full_well_e"], dr["full_well_unc_e"]; pf = P["full_well_e"]["value"]
    cmp_rows.append(("Full well", f"≈ {pf:,} e⁻", f"{n(fw, 0, comma=True)} ± {n(fwu, 0, comma=True)} e⁻",
                     f"{100 * (fw / pf - 1):+.0f} %: full well ∝ 1/gain, so this is a gain difference; ours is one green site at ISO {R['iso_of_noise_measurement']} from monitor flats",
                     P["full_well_e"]))
    n_px = R["raw_width_px"] * R["raw_height_px"]
    norm = 0.5 * math.log2(n_px / 8e6)
    v, u = R["dynamic_range_stops"]
    cmp_rows.append(("Dynamic range (SNR = 1)", f"{P['dxomark_dr_ev']['value']} EV (8 MP print)",
                     f"{n(v + norm, 2)} ± {n(u, 2)} EV<br><span class=small>{n(v, 2)} per pixel + {n(norm, 2)} to 8 MP</span>",
                     f"{v + norm - P['dxomark_dr_ev']['value']:+.2f} EV; the gain's fit-weighting systematic (see notes) is larger than the stated uncertainty",
                     P["dxomark_dr_ev"]))
cmp_rows.append(("Conversion gain switch", f"ISO {P['conversion_gain_change_iso']['value']}", "not measured",
                 f"noise measured at ISO {R['iso_of_noise_measurement']}; colour charts were shot at ISO 400, on the other side of the switch",
                 P["conversion_gain_change_iso"]))
srcs = []
def ref(src):
    if src["source"] not in srcs:
        srcs.append(src["source"])
    return f"<sup>[{srcs.index(src['source']) + 1}]</sup>"
cmp_table = "".join(f"<tr><td>{a}</td><td class=v>{b}{ref(src)}</td><td class=v>{c}</td><td class=m>{d}</td></tr>"
                    for a, b, c, d, src in cmp_rows)
cmp_sources = " ".join(f"[{i + 1}] {html.escape(t)}." for i, t in enumerate(srcs))

table = "\n".join(f"<tr><td>{a}</td><td class=v>{b}</td><td>{c}</td><td class=m>{d}</td></tr>" for a, b, c, d in rows)
transfer = "".join(f"<tr><td>{t['round']}</td><td>{t['file']}</td><td class=v>{n(t['mean'], 2)}</td><td class=v>{n(t['worst'], 2)}</td>"
                   f"<td>{html.escape(t['worst_patch'])}</td></tr>" for t in col["transfer"])
notes = "".join(f"<li>{html.escape(n)}</li>" for n in R.get("_notes", []))

page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Nikon Z50 datasheet</title>
<style>
@page {{ size: letter; margin: 0.55in 0.6in; }}
body {{ font: 9pt/1.3 -apple-system, "Helvetica Neue", Arial, sans-serif; color:#1b1b1b; max-width: 7.4in; margin: auto; }}
h1 {{ font-size: 16pt; margin: 0 0 2px; }} h2 {{ font-size: 11pt; margin: 12px 0 4px; border-bottom: 1px solid #ccc; }}
.sub {{ color:#555; margin-bottom: 8px; }}
table {{ border-collapse: collapse; width: 100%; }} td, th {{ border-bottom: 1px solid #e3e3e3; padding: 1.5px 4px; vertical-align: top; }}
th {{ text-align:left; background:#f2f2f2; }} td.v {{ white-space: nowrap; font-variant-numeric: tabular-nums; }}
td.m {{ color:#444; font-size: 8pt; }} td {{ font-size: 8.6pt; }} .notes li, ul li, ol li {{ margin-bottom: 2px; }}
.figs > div {{ break-inside: avoid; }} .figs {{ display:grid; grid-template-columns: 1fr 1fr; gap: 6px; }} .wide {{ grid-column: 1 / 3; }}
.pb {{ break-before: page; }} code {{ font-size: 8.6pt; }} .small {{ font-size: 8.4pt; color:#555; }}
</style></head><body>
<h1>Nikon Z50 — Measured Camera Datasheet</h1>
<div class=sub>{html.escape(R['camera'])} · Marco Martinez Corral (marcom@pdx.edu) · EE 513 Project 1 ·
https://github.com/MarcoMartinezC/EE513Project1 · {html.escape(R['_generated_by'])}</div>
<p>All values are computed from the raw captures by <code>project1.ipynb</code> and copied from <code>results.json</code>;
uncertainties are 1σ unless stated. The noise measurements were made at ISO {R['iso_of_noise_measurement']}.</p>
<h2>Summary</h2>
<table><tr><th>Parameter</th><th>Value</th><th>Unit</th><th>Method / note</th></tr>{table}</table>
<h2>Comparison with published figures</h2>
<p class=small>Nikon publishes sensor size, pixel count and bit depth only. Gain, read noise, full well and dynamic range
are compared with independent measurements, labelled as such.</p>
<table><tr><th>Quantity</th><th>Published</th><th>Measured here</th><th>Difference and explanation</th></tr>{cmp_table}</table>
<p class=small>{cmp_sources}</p>
<h2>What was not measured, and caveats</h2><ul class=notes>{notes}</ul>

<h2>Measurements</h2>
<div class=figs>
<div>{img('ptc')}</div><div>{img('snr')}</div>
<div class=wide>{img('mtf_curves', '92%')}</div>
<div class=wide>{img('color', '92%')}</div>
<div class=wide>{img('geometry_undistort', '72%')}</div>
</div>
<h2>One colour matrix across illuminants (chart A, matrix fitted under Illuminant 1)</h2>
<table><tr><th>Round</th><th>File</th><th>Mean ΔE<sub>00</sub></th><th>Worst ΔE<sub>00</sub></th><th>Worst patch</th></tr>{transfer}</table>

<p class=small>Decisions, verification and AI use are in the one-page statement (<code>statement.pdf</code>).
Reproduce: <code>python scripts/fetch_data.py</code> → Restart &amp; Run All on <code>project1.ipynb</code> →
<code>pytest test_characterization.py</code> → <code>python make_datasheet.py</code>, or all of it with <code>python reproduce.py</code>.</p>
</body></html>"""

STYLE = page[page.index("<style>"):page.index("</style>") + 8]
statement = (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Decisions and verification</title>{STYLE}"
             f"<style>body{{font-size:8.9pt}} h2{{margin-top:0}}</style></head><body>"
             f"{md_to_html((ROOT / 'datasheet_statement.md').read_text())}</body></html>")

# README results table, between markers, from results.json
UNITS = {"focal_length_px": "px", "focal_length_mm": "mm", "principal_point_x_px": "px", "principal_point_y_px": "px",
         "reprojection_rms_px": "px", "mtf50_center_cy_per_px": "cy/px", "mtf50_corner_mean_cy_per_px": "cy/px",
         "mtf50_corner_worst_cy_per_px": "cy/px", "conversion_gain_dn_per_e": "DN/e⁻", "read_noise_e": "e⁻",
         "dark_current_e_per_s": "e⁻/s", "black_level_dn": "DN", "dynamic_range_stops": "stops"}
lines = ["| Quantity (`results.json` key) | Value ± 1σ | Unit |", "| --- | --- | --- |"]
for k, v in R.items():
    if k.startswith("_") or not (isinstance(v, list) or v is None):
        continue
    val = "not measured" if v is None else (f"{v[0]:g} ± {v[1]:g}" if v[1] is not None else f"{v[0]:g}")
    lines.append(f"| `{k}` | {val} | {UNITS.get(k, '')} |")
readme = ROOT / "README.md"
txt = readme.read_text()
a, b = "<!-- RESULTS:START -->", "<!-- RESULTS:END -->"
if a in txt and b in txt:
    txt = txt[:txt.index(a) + len(a)] + "\n" + "\n".join(lines) + "\n" + txt[txt.index(b):]
    readme.write_text(txt)
    print("updated results table in README.md")

chrome = next((c for c in [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chromium-browser"),
] if c and Path(c).exists()), None)
for name, content in [("datasheet", page), ("statement", statement)]:
    h = ROOT / f"{name}.html"
    h.write_text(content)
    if chrome:
        subprocess.run([chrome, "--headless", "--disable-gpu", "--no-sandbox", "--no-pdf-header-footer",
                        f"--print-to-pdf={ROOT / (name + '.pdf')}", h.as_uri()], check=True, capture_output=True)
        print(f"wrote {name}.pdf")
    else:
        print(f"wrote {name}.html; Chrome not found, so open it and Print -> Save as PDF (Letter, no headers)",
              file=sys.stderr)
