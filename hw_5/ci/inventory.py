#!/usr/bin/env python3
"""Generate Ansible inventory from validated Jenkins parameters."""

import json
import os
from pathlib import Path
import re


host = os.environ["DEPLOY_HOST"]
user = os.environ["SSH_USER"]
version = os.environ["ARTIFACT_VERSION"]
ssh_port = int(os.environ.get("DEPLOY_PORT", "22"))
app_port = int(os.environ.get("APP_PORT", "8080"))
if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", host):
    raise ValueError("Invalid DEPLOY_HOST")
if not re.fullmatch(r"[a-z_][a-z0-9_-]*", user):
    raise ValueError("Invalid SSH_USER")
if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}", version) or ".." in version:
    raise ValueError("Invalid artifact version")
if not 1 <= ssh_port <= 65535 or not 1024 <= app_port <= 65535:
    raise ValueError("Invalid port")
artifact = Path("downloads/app.jar").resolve()
if not artifact.is_file():
    raise ValueError("Downloaded artifact not found")
directory = Path(".local")
directory.mkdir(exist_ok=True)
(directory / "inventory.json").write_text(json.dumps({
    "all": {
        "hosts": {
            "appserver": {"ansible_host": host, "ansible_user": user, "ansible_port": ssh_port}
        },
        "vars": {"artifact_path": str(artifact), "release_version": version, "app_port": app_port},
    }
}))
