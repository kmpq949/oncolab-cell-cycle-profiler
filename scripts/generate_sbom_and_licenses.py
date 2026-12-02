"""Generate dependency license inventory and CycloneDX SBOM for enterprise compliance."""

from __future__ import annotations

import importlib.metadata as md
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PKG_DIR = REPO_ROOT / "packaging"


def main() -> None:
    PKG_DIR.mkdir(parents=True, exist_ok=True)
    dists = sorted(md.distributions(), key=lambda d: (d.metadata["Name"] or "").lower())
    lines = [
        "# Third-Party Dependency License Inventory (Python Backend)",
        "",
        "| Package | Version | License |",
        "| --- | --- | --- |",
    ]
    for d in dists:
        name = d.metadata["Name"] or "unknown"
        ver = d.version or ""
        lic = d.metadata.get("License-Expression") or d.metadata.get("License") or "See package metadata"
        lic_short = " ".join(str(lic).splitlines())[:90]
        lines.append(f"| `{name}` | `{ver}` | {lic_short} |")
    (PKG_DIR / "LICENSE_INVENTORY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Generate CycloneDX JSON SBOM via pip-audit
    sbom_path = PKG_DIR / "sbom-python.cdx.json"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip_audit",
            "--format",
            "cyclonedx-json",
            "--output",
            str(sbom_path),
            "--progress-spinner",
            "off",
        ],
        check=False,
    )
    print(f"Wrote {PKG_DIR / 'LICENSE_INVENTORY.md'} and {sbom_path}")


if __name__ == "__main__":
    main()
