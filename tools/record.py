"""Step 2 - Codegen starts ALREADY authenticated (via tools/login.py), so no
login clicks/credentials are ever recorded. Original output is kept untouched."""
import subprocess, sys, pathlib
from datetime import datetime
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _common import ROOT, STATE, base_url

if not STATE.exists():
    sys.exit("Run tools/login.py first.")
stage = sys.argv[1] if len(sys.argv) > 1 else "stage1"
out = ROOT / "recordings" / "raw" / f"{stage}_{datetime.now():%Y%m%d_%H%M%S}.py"
out.parent.mkdir(parents=True, exist_ok=True)
subprocess.run([sys.executable, "-m", "playwright", "codegen", "--target", "python",
                "--load-storage", str(STATE), "-o", str(out), base_url()], check=True)
print("Original recording saved:", out)
