"""Trusted pipeline entry point. Run only from the default branch checkout."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
from urllib.request import urlopen

from .store.engine import Engine, CASES, validate

BASE = Path(__file__).resolve().parent
STORE = BASE / "store"

def azure(*args):
    program = shutil.which("az.cmd") if os.name == "nt" else shutil.which("az")
    return subprocess.check_output([program, *args, "--only-show-errors"], text=True).strip()

def deploy(options):
    if not re.fullmatch(r"[a-f0-9]{40}", options.sha):
        raise ValueError("Invalid source SHA")
    group, acr, prefix = (os.environ[f"LAB10_{name}"] for name in ("RG", "ACR", "PREFIX"))
    sides = ("students","ai") if options.side == "both" else (options.side,)
    rule_content = Path(options.rules).read_text(encoding="utf-8-sig")
    rules = validate(json.loads(rule_content))
    engine = Engine(rules)
    healthy = engine.probes([])
    if not all(result[0] for result in healthy.values()):
        raise ValueError("At least one scenario fails without faults.")
    # Exercise every branch with injected incidents. Some failing checks are expected in a race.
    engine.probes(CASES)
    print("Validated rules and ran the four baseline checks", flush=True)
    tag = "lab10:"+options.sha
    try:
        digest = azure("acr","repository","show","--name",acr,"--image",tag,"--query","digest","-o","tsv")
    except subprocess.CalledProcessError:
        with tempfile.TemporaryDirectory() as context:
            for name in ("Dockerfile","__init__.py","engine.py","shop_server.py","team.html"):
                shutil.copyfile(STORE/name,Path(context)/name)
            (Path(context)/"rules.json").write_text(json.dumps(rules),encoding="utf-8")
            print("Building the tested image",flush=True)
            azure("acr","build","--registry",acr,"--image",tag,context,"--no-logs","-o","none")
        digest = azure("acr","repository","show","--name",acr,"--image",tag,"--query","digest","-o","tsv")
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise ValueError("Registry did not return a valid image digest")
    infra = json.loads(azure("deployment","group","show","-g",group,"--name",prefix+"-infra",
                             "--query","properties.outputs","-o","json"))
    get = lambda key: infra[key]["value"]
    for side in sides:
        print(f"Deploying {side} from {digest}", flush=True)
        token = os.environ["LAB10_TOKEN_"+side.upper()]
        # Keep the secret out of CLI command arguments and output.
        with tempfile.TemporaryDirectory() as work:
            params = Path(work)/"secret.json"
            params.write_text(json.dumps({
                "$schema":"https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#",
                "contentVersion":"1.0.0.0", "parameters":{"token":{"value":token}},
            }),encoding="utf-8")
            url = azure("deployment","group","create","-g",group,"--name",prefix+"-"+side,
                        "--template-file",str(BASE/"app.bicep"),"--parameters","@"+str(params),
                        f"prefix={prefix}",f"registryHost={get('registry')}",
                        f"environmentId={get('environmentId')}",f"identityId={get('identityId')}",
                        f"image={get('registry')}/lab10@{digest}",f"version={options.sha}",f"side={side}",
                        "--query","properties.outputs.url.value","-o","tsv")
        for _ in range(40):
            try:
                with urlopen(url+"/health",timeout=5) as response:
                    if json.load(response)["version"] == options.sha:
                        print(side, url, options.sha, flush=True)
                        break
            except OSError:
                pass
            time.sleep(3)
        else:
            raise TimeoutError(f"{side}: expected revision never served /health")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--side",choices=("students","ai","both"),required=True)
    parser.add_argument("--sha",required=True)
    parser.add_argument("--rules",required=True)
    deploy(parser.parse_args())
