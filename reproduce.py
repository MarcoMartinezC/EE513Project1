"""
One command: fetch data (if missing), run the notebook top to bottom, run the tests,
and build the datasheet and statement.

    python reproduce.py
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("EE513_DATA", ROOT / "data"))


def run(*cmd, check=True):
    print("\n$", " ".join(map(str, cmd)), flush=True)
    return subprocess.run(list(map(str, cmd)), cwd=ROOT, check=check).returncode


if not all((DATA / d).is_dir() for d in ("calibration", "edges", "flats", "darks", "color")):
    run(sys.executable, "scripts/fetch_data.py")
run(sys.executable, "-m", "jupyter", "nbconvert", "--execute", "--to", "notebook", "--inplace",
    "--ExecutePreprocessor.timeout=1800", "project1.ipynb")
tests_rc = run(sys.executable, "-m", "pytest", "test_characterization.py", "-q", check=False)
run(sys.executable, "make_datasheet.py")
print("\nDone: results.json, figures/, datasheet.pdf, statement.pdf, README results table.")
if tests_rc:
    sys.exit("Some tests failed; see the pytest output above.")
