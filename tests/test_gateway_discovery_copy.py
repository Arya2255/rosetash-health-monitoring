# -*- coding: utf-8 -*-
"""src/gateway_discovery.py is the bundled copy used by flet build (tools/ is not packaged).

It must stay byte-identical to tools/gateway_discovery.py. Run: python tests/test_gateway_discovery_copy.py
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    a = (ROOT / "tools" / "gateway_discovery.py").read_bytes()
    b = (ROOT / "src" / "gateway_discovery.py").read_bytes()
    assert a == b, "src/gateway_discovery.py is out of sync with tools/gateway_discovery.py"
    src = (ROOT / "src" / "views" / "network_fix.py").read_text(encoding="utf-8")
    assert "from tools." not in src, "network_fix must not import from tools/ (not bundled by flet build)"
    print("OK - bundled gateway_discovery copy in sync")


if __name__ == "__main__":
    main()
