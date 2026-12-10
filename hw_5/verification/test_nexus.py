"""Tests against a local HTTP stub, not a running Nexus instance."""

import base64
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location("nexus", Path(__file__).parents[1] / "ci/nexus.py")
nexus = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nexus)


class TransferTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = {}
        files = cls.files
        authorization = "Basic " + base64.b64encode(b"tester:test-password").decode()

        class Handler(BaseHTTPRequestHandler):
            def do_PUT(self):
                if self.headers.get("Authorization") != authorization:
                    self.send_error(401)
                    return
                files[self.path] = self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(201)
                self.end_headers()

            def do_GET(self):
                if self.headers.get("Authorization") != authorization:
                    self.send_error(401)
                    return
                if self.path not in files:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(files[self.path])

            def log_message(self, *args):
                pass

        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        self.files.clear()
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.source = self.root / "input.jar"
        self.source.write_bytes(b"test artifact content")
        self.environment = patch.dict(os.environ, {
            "NEXUS_URL": f"http://127.0.0.1:{self.server.server_port}",
            "NEXUS_REPOSITORY": "lab5-raw",
            "NEXUS_USER": "tester",
            "NEXUS_PASSWORD": "test-password",
        })
        self.environment.start()
        self.output = redirect_stdout(io.StringIO())
        self.output.__enter__()

    def tearDown(self):
        self.output.__exit__(None, None, None)
        self.environment.stop()
        self.directory.cleanup()

    def upload(self):
        nexus.transfer("upload", "build-1", self.source)

    def test_round_trip(self):
        self.upload()
        destination = self.root / "download.jar"
        nexus.transfer("download", "build-1", destination)
        self.assertEqual(self.source.read_bytes(), destination.read_bytes())

    def test_corrupted_artifact_is_not_deployed(self):
        self.upload()
        self.files["/repository/lab5-raw/hw5/build-1/hw5-app-build-1.jar"] = b"corrupted"
        destination = self.root / "download.jar"
        with self.assertRaises(ValueError):
            nexus.transfer("download", "build-1", destination)
        self.assertFalse(destination.exists())
        self.assertFalse(destination.with_suffix(".jar.part").exists())

    def test_missing_artifact_fails(self):
        with self.assertRaises(nexus.HTTPError):
            nexus.transfer("download", "missing", self.root / "download.jar")

    def test_invalid_version_is_rejected(self):
        for version in ["../escape", "..", "bad version", "", "-option"]:
            with self.subTest(version=version), self.assertRaises(ValueError):
                nexus.transfer("upload", version, self.source)

    def test_credentials_rejected(self):
        with patch.dict(os.environ, {"NEXUS_PASSWORD": "wrong"}), self.assertRaises(nexus.HTTPError):
            self.upload()


if __name__ == "__main__":
    unittest.main()
