# -*- coding: utf-8 -*-
"""صفحهٔ «تغییرات نسخه» — لیست مشکلات حل‌شده و تغییرات هر نسخه برنامه.

این صفحه مستقل از وضعیت ورود است تا заметهٔ تغییرات هم قبل از ورود قابل مشاهده باشد.
"""

import flet as ft

import data
from components.common import card, section_header, txt
from theme import BORDER, FONT, FONT_B, FONT_MED, INK, TEXT_MUTED, WHITE


def changelog_view(app):
    del app  # این صفحه مستقل از وضعیت کاربر است

    entries = list(data.CHANGELOG)  # جدیدترین نسخه اول

    rows = []
    for entry in entries:
        detail_rows = [
            ft.Row(
                [
                    ft.Icon(ft.Icons.ARROW_DROP_DOWN, size=14, color=TEXT_MUTED),
                    txt(d, size=12, font=FONT, color=TEXT_MUTED),
                ],
                spacing=6,
                tight=True,
            )
            for d in entry["details"]
        ]
        rows.append(
            card(
                ft.Column(
                    [
                        ft.Row(
                            [
                                ft.Column(
                                    [
                                        txt(
                                            f"نسخه {entry['version']}",
                                            size=15,
                                            font=FONT_B,
                                            color=INK,
                                        ),
                                        txt(
                                            entry["date"],
                                            size=11,
                                            font=FONT,
                                            color=TEXT_MUTED,
                                        ),
                                    ],
                                    spacing=2,
                                ),
                                ft.Container(expand=True),
                                txt(
                                    entry["summary"],
                                    size=13,
                                    font=FONT_MED,
                                    color=INK,
                                    weight=ft.FontWeight.W_600,
                                ),
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.START,
                        ),
                        ft.Container(height=8),
                        ft.Column(detail_rows, spacing=4),
                    ],
                    spacing=0,
                ),
            )
        )

    return ft.Container(
        content=ft.Column(
            [
                section_header(
                    "تغییرات نسخه",
                    "مشکل-solving و تغییرات انجام‌شده در هر نسخه برنامه",
                ),
                ft.Container(height=12),
                ft.Column(rows, spacing=10, scroll=ft.ScrollMode.AUTO, expand=True),
            ],
            spacing=0,
        ),
        expand=True,
        padding=16,
    )
