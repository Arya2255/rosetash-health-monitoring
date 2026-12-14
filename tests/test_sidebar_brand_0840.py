"""The sidebar header shows the safety-and-health title (version 0.8.40)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import flet as ft  # noqa: E402
from components.sidebar import build_sidebar  # noqa: E402

TITLE = "ایمنی و پایش سلامت کارکنان"


def _texts(control):
    found = []
    value = getattr(control, "value", None)
    if isinstance(value, str):
        found.append(value)
    for attr in ("content", "controls"):
        child = getattr(control, attr, None)
        if child is None:
            continue
        for item in (child if isinstance(child, list) else [child]):
            if isinstance(item, ft.Control):
                found.extend(_texts(item))
    return found


class SidebarBrandTitleTests(unittest.TestCase):
    def test_header_shows_safety_title(self):
        texts = _texts(build_sidebar("employees", lambda _: None))
        self.assertIn(TITLE, texts)
        self.assertNotIn("پایش سلامت کارکنان", texts)


if __name__ == "__main__":
    unittest.main()
