"""Prints the versions in images/ai-workspace as Markdown, for the release notes."""

import json
import re
import sys
from pathlib import Path

folder = Path("images/ai-workspace")
catalog = json.loads((folder / "catalog.json").read_text())
print(f"Image: `{sys.argv[1]}`\n\n| Component | Version | In the image |\n|---|---|---|")
for name, agent in catalog["agents"].items():
    if "npm" in agent:
        lock = json.loads((folder / "agents" / name / "package-lock.json").read_text())
        version = lock["packages"][f"node_modules/{agent['npm']}"]["version"]
    else:
        version = (folder / "agents" / name / "requirements.in").read_text().strip().split("==")[1]
    print(f"| {agent['name']} | {version} | {'yes' if agent['bundled'] else 'downloaded on first start'} |")
print(f"| Rex | {catalog['rex']['version']} | downloaded on first start |")
dockerfile = (folder / "Dockerfile").read_text()
print(f"| Herdr Core | {re.search(r'HERDR_CORE_VERSION=(.+)', dockerfile)[1]} | yes |")
for image, version in re.findall(r"^FROM (\w+):([\w.]+)", dockerfile, re.M):
    print(f"| {image} | {version} | yes |")
