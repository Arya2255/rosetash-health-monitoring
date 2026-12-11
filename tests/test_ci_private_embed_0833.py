# -*- coding: utf-8 -*-
"""The GitHub build must embed the owner's private settings before upload.

اجرا: python tests/test_ci_private_embed_0833.py
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github/workflows/build-windows-single.yml").read_text(encoding="utf-8")


def main() -> None:
    embed = WORKFLOW.index("Embed owner mail and tunnel settings")
    smoke = WORKFLOW.index("Verify private profile auto-import")
    upload = WORKFLOW.index("Upload the single executable")
    assert smoke < embed < upload, "embed step must run after tests and before upload"
    block = WORKFLOW[embed:upload]
    assert "hashFiles('private-deployment/rosetash-remote.json')" in block
    assert "scripts/personalize_windows_exe.py" in block
    assert "ROZTASH_CF_HOME" in block and "ROZTASH_BRIDGE_DB" in block
    print("OK - CI embeds private settings before upload")


if __name__ == "__main__":
    main()
