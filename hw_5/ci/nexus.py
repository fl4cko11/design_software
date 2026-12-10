#!/usr/bin/env python3
"""Upload/download a versioned JAR in a Nexus raw (hosted) repository."""

import argparse
import base64
import hashlib
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Не передаем Authorization на другой адрес при перенаправлении.
        raise HTTPError(req.full_url, code, "Redirect refused", headers, fp)


def transfer(operation, version, file_path):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}", version) or ".." in version:
        raise ValueError("Invalid artifact version")
    repository = os.environ.get("NEXUS_REPOSITORY", "lab5-raw")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", repository):
        raise ValueError("Invalid repository name")
    base = os.environ["NEXUS_URL"].rstrip("/")
    url = urlsplit(base)
    if (url.scheme not in {"http", "https"} or not url.netloc or url.username
            or url.query or url.fragment):
        raise ValueError("Invalid NEXUS_URL")
    username, password = os.environ["NEXUS_USER"], os.environ["NEXUS_PASSWORD"]
    if not username or not password:
        raise ValueError("Nexus credentials are empty")
    authorization = "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()
    remote = f"{base}/repository/{repository}/hw5/{version}/hw5-app-{version}.jar"
    opener = build_opener(NoRedirect())
    path = Path(file_path)

    def request(address, data=None):
        req = Request(address, data=data, method="PUT" if data is not None else "GET")
        req.add_header("Authorization", authorization)
        req.add_header("Content-Type", "application/octet-stream")
        try:
            return opener.open(req, timeout=30)
        except HTTPError as error:
            error.close()
            raise

    if operation == "upload":
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        with request(remote, data):
            pass
        with request(remote + ".sha256", (digest + "\n").encode()):
            pass
        print(f"Uploaded hw5/{version}/hw5-app-{version}.jar; SHA-256={digest}")
    else:
        with request(remote + ".sha256") as response:
            expected = response.read(1024).decode().strip()
        if not re.fullmatch(r"[a-f0-9]{64}", expected):
            raise ValueError("Invalid SHA-256 file")
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".part")
        digest = hashlib.sha256()
        total = 0
        try:
            with request(remote) as response, temporary.open("wb") as output:
                while chunk := response.read(65536):
                    total += len(chunk)
                    if total > 32 * 1024 * 1024:
                        raise ValueError("Artifact exceeds 32 MiB")
                    digest.update(chunk)
                    output.write(chunk)
            if digest.hexdigest() != expected:
                raise ValueError("Artifact SHA-256 mismatch; deployment blocked")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
        print(f"Downloaded and verified {path.name}; SHA-256={expected}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["upload", "download"])
    parser.add_argument("--version", required=True)
    parser.add_argument("--file", required=True)
    args = parser.parse_args()
    try:
        transfer(args.operation, args.version, args.file)
    except HTTPError as error:
        print(f"Nexus returned HTTP {error.code}; operation failed", file=sys.stderr)
        sys.exit(1)
    except (ValueError, KeyError, OSError, URLError) as error:
        # Содержимое ответов Nexus и credentials не выводятся в лог Jenkins.
        print(f"Artifact operation failed: {type(error).__name__}", file=sys.stderr)
        sys.exit(1)
