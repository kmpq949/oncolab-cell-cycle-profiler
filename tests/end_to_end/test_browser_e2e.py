"""Real headless Chromium Playwright end-to-end browser verification for OncoLab Studio.

Starts the real FastAPI backend serving the built React production bundle on
127.0.0.1:8766 with an isolated temporary ONCOLAB_DATA_DIR, drives the complete
scientific workflow through the browser UI, and asserts zero console errors,
zero uncaught page errors, and zero failed HTTP requests.

Run with:
    python3 tests/end_to_end/test_browser_e2e.py
"""

from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PORT = 8766
BASE_URL = f"http://127.0.0.1:{PORT}"


def _resolve_backend_python() -> str:
    venv_py = REPO_ROOT / ".venv" / "bin" / "python"
    if venv_py.exists():
        return str(venv_py)
    return sys.executable


def _wait_for_server(timeout_s: float = 20.0) -> dict:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        conn: http.client.HTTPConnection | None = None
        try:
            conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=2)
            conn.request("GET", "/api/health")
            resp = conn.getresponse()
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
        except Exception:
            time.sleep(0.4)
        finally:
            if conn is not None:
                conn.close()
    raise RuntimeError(f"Backend server failed to become healthy at {BASE_URL}/api/health within {timeout_s}s")


def run_browser_e2e() -> None:
    from playwright.sync_api import sync_playwright

    dist_index = REPO_ROOT / "frontend" / "dist" / "index.html"
    assert dist_index.exists(), f"Built frontend bundle not found at {dist_index}. Run `npm --prefix frontend run build` first."

    backend_py = _resolve_backend_python()
    console_errors: list[str] = []
    page_errors: list[str] = []
    failed_responses: list[str] = []

    with tempfile.TemporaryDirectory(prefix="oncolab_e2e_") as tmp_dir:
        env = os.environ.copy()
        env["ONCOLAB_DATA_DIR"] = tmp_dir
        env["ONCOLAB_HOST"] = "127.0.0.1"
        env["ONCOLAB_PORT"] = str(PORT)

        proc = subprocess.Popen(
            [backend_py, "-m", "backend.api.main"],
            cwd=str(REPO_ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        try:
            health = _wait_for_server()
            assert health.get("status") == "ok", f"Unexpected health payload: {health}"
            print(f"[E2E] Live backend healthy: v{health.get('version')} at {BASE_URL}")

            chrome_path = "/usr/bin/google-chrome"
            launch_kwargs: dict = {"headless": True, "args": ["--no-sandbox", "--disable-dev-shm-usage"]}
            if Path(chrome_path).exists():
                launch_kwargs["executable_path"] = chrome_path

            with sync_playwright() as p:
                browser = p.chromium.launch(**launch_kwargs)
                context = browser.new_context(viewport={"width": 1440, "height": 900})
                page = context.new_page()
                page.set_default_timeout(30_000)

                page.on(
                    "console",
                    lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
                )
                page.on("pageerror", lambda err: page_errors.append(str(err)))
                page.on(
                    "response",
                    lambda resp: failed_responses.append(f"{resp.status} {resp.url}")
                    if resp.status >= 400
                    else None,
                )

                # 1. Dashboard: RUO badge & dark mode toggle
                page.goto(BASE_URL, wait_until="networkidle")
                page.get_by_text("OncoLab Studio — Cell Cycle & Apoptosis Profiler").first.wait_for()
                page.get_by_text("Research Use Only").first.wait_for()
                theme_btn = page.get_by_title("Toggle Light / Dark Mode")
                theme_btn.click()
                assert page.evaluate("document.documentElement.classList.contains('dark')") is True
                theme_btn.click()
                assert page.evaluate("document.documentElement.classList.contains('dark')") is False
                print("[E2E] 1/11 Dashboard loaded, RUO badge verified, dark mode toggled cleanly.")

                # 2. Load 96-well synthetic Harmony example -> Import & Marker Map
                page.get_by_role("button", name="96-Well 2D Assay (~21.7k cells)").click()
                page.get_by_text("21,703 cells").first.wait_for(timeout=30_000)
                page.get_by_text("Interactive Marker & Feature Mapping").wait_for()
                page.get_by_role("button", name="Validate & Save Mapping").click()
                page.get_by_text("integrated_dapi").wait_for(timeout=15_000)
                selected_vals = page.locator("select").evaluate_all("els => els.map(e => e.value)")
                assert "Nuclei - Intensity Nucleus DAPI Sum" in selected_vals, f"Expected integrated DAPI column in {selected_vals}"
                print("[E2E] 2/11 96-well Harmony example loaded (21,703 cells) & integrated DAPI mapped.")

                # 3. Plate Map Designer
                page.locator("aside").get_by_role("button", name="Plate Map Designer").click()
                page.get_by_text("A01").first.wait_for()
                page.get_by_text("H12").first.wait_for()
                print("[E2E] 3/11 Plate Map Designer rendered 96-well grid (A01–H12).")

                # 4. QC & DNA Calibration
                page.locator("aside").get_by_role("button", name="QC & DNA Calibration").click()
                page.get_by_role("button", name="Fit Reference DNA Model").click()
                page.get_by_text("Calibration Diagnostics").wait_for(timeout=30_000)
                page.get_by_text("G2/G1 ratio:").wait_for()
                print("[E2E] 4/11 Reference-well DNA calibration completed and diagnostics rendered.")

                # 5. Thresholds & Gating Studio -> Classification
                page.locator("aside").get_by_role("button", name="Thresholds & Gating Studio").click()
                run_btn = page.get_by_role("button", name="Run Classification")
                run_btn.wait_for()
                # Allow auto-threshold estimation to settle before clicking Run Classification
                page.wait_for_timeout(1200)
                run_btn.click()
                page.get_by_text("Latest Classification Summary").wait_for(timeout=45_000)
                print("[E2E] 5/11 Biologically constrained cell-cycle & apoptosis classification completed.")

                # 6. Plate Viewer & Populations -> Well Inspector (A07 = Palbociclib)
                page.locator("aside").get_by_role("button", name="Plate Viewer & Populations").click()
                well_a07 = page.locator("button[title^='A07']").first
                well_a07.wait_for(timeout=20_000)
                well_a07.click()
                page.get_by_text("Well Inspector — A07").wait_for(timeout=15_000)
                page.get_by_text("Palbociclib").first.wait_for()
                print("[E2E] 6/11 Plate Viewer heatmap rendered & Well Inspector (A07 -> Palbociclib) verified.")

                # 7. Pharmacology (4PL/3PL)
                page.locator("aside").get_by_role("button", name="Pharmacology (4PL/3PL)").click()
                page.get_by_role("button", name="Fit Dose-Response Curves").click()
                page.get_by_text("Fitted Pharmacology Potency Table").wait_for(timeout=30_000)
                page.get_by_text("Palbociclib").first.wait_for()
                print("[E2E] 7/11 Pharmacology 4PL well-replicate curves fitted and potency table rendered.")

                # 8. Scientific Figures Studio
                page.locator("aside").get_by_role("button", name="Scientific Figures Studio").click()
                page.locator(".js-plotly-plot").first.wait_for(timeout=20_000)
                print("[E2E] 8/11 Scientific Figures Studio Plotly figure rendered.")

                # 9. Phenotyping & ML
                page.locator("aside").get_by_role("button", name="Phenotyping & ML").click()
                page.get_by_role("button", name="Run Phenotyping").click()
                page.get_by_text("Reference-Compound Phenotypic Similarity (Cosine)").wait_for(timeout=45_000)
                print("[E2E] 9/11 Exploratory Phenotyping embedding & reference similarity rendered.")

                # 10. Scientific Brief
                page.locator("aside").get_by_role("button", name="Scientific Brief").click()
                page.get_by_text("100% Local Deterministic").wait_for(timeout=20_000)
                print("[E2E] 10/11 Read-only Scientific Brief & local deterministic AI policy verified.")

                # 11. Export Center & History (PDF Report + Module Manifest)
                page.locator("aside").get_by_role("button", name="Export Center & History").click()
                pdf_card = page.get_by_text("Multi-Page Vector PDF Report (.pdf)")
                pdf_card.wait_for()
                page.get_by_text("Inspect OncoLab Module Manifest (JSON)").wait_for()
                pdf_href = page.locator("a[href*='/pdf-report']").first.get_attribute("href")
                assert pdf_href, "Expected PDF report download anchor href"
                pdf_url = pdf_href if pdf_href.startswith("http") else f"{BASE_URL}{pdf_href}"
                pdf_resp = page.request.get(pdf_url)
                assert pdf_resp.status == 200, f"PDF download HTTP {pdf_resp.status}"
                pdf_bytes = pdf_resp.body()
                assert pdf_bytes.startswith(b"%PDF-") and len(pdf_bytes) > 10_000
                print(f"[E2E] 11/11 Export Center & native PDF report verified ({len(pdf_bytes):,} bytes).")

                browser.close()

            assert not console_errors, f"Browser console errors detected: {console_errors}"
            assert not page_errors, f"Uncaught page errors detected: {page_errors}"
            assert not failed_responses, f"Failed HTTP responses detected: {failed_responses}"
            print("[E2E] ALL 11 BROWSER WORKFLOW CHECKS PASSED WITH ZERO CONSOLE/PAGE/HTTP ERRORS.")
        except Exception:
            if console_errors:
                print(f"[E2E DIAGNOSTIC] console_errors={console_errors}")
            if page_errors:
                print(f"[E2E DIAGNOSTIC] page_errors={page_errors}")
            if failed_responses:
                print(f"[E2E DIAGNOSTIC] failed_responses={failed_responses}")
            raise
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    run_browser_e2e()
