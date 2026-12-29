# -*- coding: utf-8 -*-
"""M5 checkpoint: real verifier run on solution/reference at small scale -> must be 56/56 PASS."""
import json, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _lib

def main():
    env = _lib.env_with_db(); env["EMR_VERIFY_SCALE"] = "small"
    out = os.path.join(tempfile.gettempdir(), "emr_ckpt_m5_report.json")
    r = _lib.run([_lib.PY, "-X", "utf8", str(_lib.PKG / "verifier" / "run_verifier.py"), "--target", str(_lib.PKG / "solution" / "reference"), "--out", out], env=env, timeout=420)
    ok = False; det = {"rc": r.returncode}
    if os.path.isfile(out):
        rep = json.loads(Path(out).read_text(encoding="utf-8"))
        ok = rep["summary"]["passed"] == 56 and rep["summary"]["failed"] == 0
        det.update({"passed": rep["summary"]["passed"], "failed": rep["summary"]["failed"]})
    _lib.finish("M5", "verifier reference 56/56 (small-scale checkpoint run)", ok, det)

if __name__ == "__main__":
    main()
