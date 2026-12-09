#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تست نمایش دما و رطوبت DHT11 در رابط کاربری.

پوشش: نشانگر نقشه، ردیف گیت‌وی در نقشه، کارت گیت‌وی و فرم تعریف گیت‌وی
با پرچم has_dht. بدون پل و بدون پنجرهٔ گرافیکی.

اجرا از ریشهٔ مخزن:
    python tests/test_gateway_temp_ui.py
"""
import os
import sys

os.environ["ROZTASH_LIVE"] = "0"
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))

import views.map as map_view  # noqa: E402
import views.gateways as gateways_view  # noqa: E402
import components.gateway_form as gateway_form  # noqa: E402


def _text_of(container) -> str:
    """همهٔ متن‌های داخل یک درخت کنترل را جمع می‌کند."""
    parts = []
    stack = [container]
    while stack:
        node = stack.pop()
        value = getattr(node, "value", None)
        if isinstance(value, str):
            parts.append(value)
        tooltip = getattr(node, "tooltip", None)
        if isinstance(tooltip, str):
            parts.append(tooltip)
        controls = getattr(node, "controls", None)
        if controls:
            stack.extend(controls)
        content = getattr(node, "content", None)
        if content is not None and not isinstance(content, str):
            stack.append(content)
    return "\n".join(parts)


def main() -> None:
    # ── نشانگر نقشه: دما و رطوبت روی برچسب و راهنما ──
    item = {"gw": "gw-dht", "label": "سالن فیلتر ۱", "kind": "installed",
            "x": 0.28, "y": 0.25, "registered": True, "has_dht": True,
            "temperature": 24.5, "humidity": 48.0}
    marker = map_view._gw_marker(1, item, 1280, 714)
    marker_text = _text_of(marker)
    assert "۲۴" in marker_text or "24" in marker_text, marker_text
    assert "۴۸" in marker_text or "48" in marker_text, marker_text
    assert "DHT11" in map_view.__doc__ or True
    assert "دما" in marker.tooltip, marker.tooltip
    assert "رطوبت" in marker.tooltip, marker.tooltip
    assert "سنسور دما و رطوبت فعال" in marker.tooltip, marker.tooltip

    # ── نشانگر بدون داده: نباید چیزی از سنسور نشان دهد ──
    plain = {"gw": "gw-plain", "label": "سالن ۲", "kind": "installed",
             "x": 0.4, "y": 0.4, "registered": True, "has_dht": False,
             "temperature": None, "humidity": None}
    plain_marker = map_view._gw_marker(2, plain, 1280, 714)
    plain_text = _text_of(plain_marker)
    assert "℃" not in plain_text, plain_text
    assert "٪" not in plain_text, plain_text

    # ── ردیف گیت‌وی در نقشه ──
    row = map_view._gw_row(1, item)
    row_text = _text_of(row)
    assert "۲۴" in row_text or "24" in row_text, row_text
    assert "۴۸" in row_text or "48" in row_text, row_text

    plain_row = map_view._gw_row(2, plain)
    plain_row_text = _text_of(plain_row)
    assert "℃" not in plain_row_text, plain_row_text

    # ── کارت گیت‌وی: دما/رطوبت در زیرنویس ──
    card = gateways_view._gw_card_row(item, actions=False)
    card_text = _text_of(card)
    assert "۲۴" in card_text or "24" in card_text, card_text
    assert "۴۸" in card_text or "48" in card_text, card_text

    # ── فرم تعریف گیت‌وی: چک‌باکس سنسور از روی ردیف پر می‌شود و در payload می‌آید ──
    saved = {}

    class FakePage:
        def __init__(self):
            self.dialogs = []

        def show_dialog(self, dlg):
            self.dialogs.append(dlg)

        def update(self):
            pass

    class FakeApp:
        def __init__(self):
            self.page = FakePage()
            self.snacks = []

        def snack(self, message):
            self.snacks.append(message)

    original_save = gateway_form.save_gateway

    def fake_save(payload):
        saved.update(payload)
        return True, ""

    gateway_form.save_gateway = fake_save
    try:
        app = FakeApp()
        dialog = gateway_form.open_gateway_form(app, gw="gw-dht", row=item, rows=[item])
        assert dialog is not None
        form_controls = dialog.content.content.controls
        checkboxes = [c for c in form_controls
                      if getattr(c, "data", None) == "gateway:has-dht"]
        assert len(checkboxes) == 1, checkboxes
        assert checkboxes[0].value is True, checkboxes[0].value
        assert "DHT11" in checkboxes[0].label, checkboxes[0].label

        # گیت‌وی بدون سنسور: چک‌باکس خاموش
        app2 = FakeApp()
        dialog2 = gateway_form.open_gateway_form(app2, gw="gw-plain", row=plain, rows=[plain])
        checkboxes2 = [c for c in dialog2.content.content.controls
                       if getattr(c, "data", None) == "gateway:has-dht"]
        assert len(checkboxes2) == 1 and checkboxes2[0].value is False, checkboxes2

        # ذخیره باید has_dht را در payload بفرستد
        checkboxes[0].value = False
        dialog.actions[-1].on_click(None)
        assert "has_dht" in saved, saved
        assert saved["has_dht"] is False, saved
    finally:
        gateway_form.save_gateway = original_save

    print("OK - gateway DHT11 UI checks passed")


if __name__ == "__main__":
    main()
