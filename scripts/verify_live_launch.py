"""Live server launch & end-to-end smoke verification script for OncoLab Studio v0.1.0."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        env = os.environ.copy()
        env["ONCOLAB_DATA_DIR"] = tmp
        env["ONCOLAB_HOST"] = "127.0.0.1"
        env["ONCOLAB_PORT"] = "8765"

        proc = subprocess.Popen(
            [sys.executable, "-m", "backend.api.main"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            ready = False
            for _ in range(30):
                try:
                    with urllib.request.urlopen("http://127.0.0.1:8765/api/health", timeout=2) as r:
                        if r.status == 200:
                            health = json.loads(r.read().decode("utf-8"))
                            assert health["status"] == "ok"
                            assert health["version"] == "0.3.0"
                            ready = True
                            break
                except Exception:
                    time.sleep(0.5)
            assert ready, "Server failed to start within 15 seconds"

            # Verify built React SPA is served at /
            with urllib.request.urlopen("http://127.0.0.1:8765/", timeout=5) as r:
                body = r.read().decode("utf-8")
                assert r.status == 200
                assert "OncoLab Studio" in body
                assert "<div id=\"root\">" in body

            # Verify live example import over HTTP
            req = urllib.request.Request(
                "http://127.0.0.1:8765/api/import/load-example?example_key=synthetic_96well",
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.loads(r.read().decode("utf-8"))
                assert data["dataset"]["plate_format"] == 96
                assert data["dataset"]["row_count"] > 20_000
                print(
                    f"LIVE LAUNCH VERIFIED: HTTP 200 on /, /api/health, and /api/import/load-example "
                    f"({data['dataset']['row_count']:,} cells imported)."
                )
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    main()
