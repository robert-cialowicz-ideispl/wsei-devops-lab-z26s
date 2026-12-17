import os
from pathlib import Path
import re
import subprocess

RULES = "lab10/cloud/store/rules.json"
source, sha, side, default = (os.environ[key] for key in ("SOURCE","SOURCE_SHA","SIDE","DEFAULT_BRANCH"))
if not re.fullmatch(r"[a-f0-9]{40}", sha):
    raise SystemExit("Invalid SHA")
if side == "both":
    if source != default:
        raise SystemExit("Baseline must come from the default branch")
elif side not in ("students","ai") or not re.fullmatch(r"lab10/[a-z0-9-]+/"+side,source):
    raise SystemExit("Branch does not match target shop")
subprocess.run(["git","fetch","--no-tags","origin","refs/heads/"+source],check=True)
latest = subprocess.check_output(["git","rev-parse","FETCH_HEAD"],text=True).strip()
if side == "both":
    # A previous trusted baseline may be replayed for reset.
    subprocess.run(["git","merge-base","--is-ancestor",sha,latest],check=True)
elif latest != sha:
    raise SystemExit("Superseded commit")
Path(os.environ["RUNNER_TEMP"],"lab10-rules.json").write_bytes(
    subprocess.check_output(["git","show",sha+":"+RULES]))
