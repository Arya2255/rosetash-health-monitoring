#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Small Windows/Linux desktop UI for the three-source visibility trace."""
from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

import visibility_trace as trace


class VisibilityTraceApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("عیب‌یابی دید مچ‌بندها")
        self.root.geometry("1120x700")
        self.root.minsize(850, 520)
        self.events: queue.Queue = queue.Queue()
        self.stop_event: threading.Event | None = None
        self.tasks: list[trace.TraceTask] = []
        self.writer: trace.TraceWriter | None = None
        self.started_at = 0.0
        self.duration = 300

        self.port = tk.StringVar()
        self.baud = tk.StringVar(value="115200")
        self.bridge_url = tk.StringVar(
            value="http://127.0.0.1:8726/api/snapshot")
        self.mac_filter = tk.StringVar()
        self.out_dir = tk.StringVar(
            value=str(Path.home() / "Documents" / "RoztashVisibilityLogs"))
        self.duration_var = tk.StringVar(value="300")
        self.status_var = tk.StringVar(value="آماده")
        self.laptop_status = tk.StringVar(value="بلوتوث لپ‌تاپ: متوقف")
        self.serial_status = tk.StringVar(value="USB گیت‌وی: انتخاب نشده")
        self.app_status = tk.StringVar(value="برنامه: متوقف")
        self.ports_status = tk.StringVar(value="")

        self._build()
        self._refresh_ports()
        self.root.after(150, self._drain_events)
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    def _build(self) -> None:
        outer = ttk.Frame(self.root, padding=12)
        outer.pack(fill="both", expand=True)
        ttk.Label(
            outer,
            text="ثبت هم‌زمان وضعیت دید مچ‌بندها",
            font=("Segoe UI", 16, "bold"),
        ).pack(anchor="e", pady=(0, 4))
        ttk.Label(
            outer,
            text="برای تفکیک Bluetooth لپ‌تاپ، ESP32 روی کابل USB و دادهٔ رسیده به برنامه",
            font=("Segoe UI", 10),
        ).pack(anchor="e", pady=(0, 10))

        settings = ttk.LabelFrame(outer, text="تنظیمات", padding=8)
        settings.pack(fill="x", pady=(0, 8))
        settings.columnconfigure(1, weight=1)
        settings.columnconfigure(3, weight=1)

        ttk.Label(settings, text="پورت USB گیت‌وی").grid(row=0, column=0, sticky="e", padx=4, pady=4)
        self.port_box = ttk.Combobox(settings, textvariable=self.port, width=18)
        self.port_box.grid(row=0, column=1, sticky="ew", padx=4, pady=4)
        ttk.Button(settings, text="تازه‌سازی پورت‌ها", command=self._refresh_ports).grid(
            row=0, column=2, padx=4, pady=4)
        ttk.Label(settings, text="سرعت سریال").grid(row=0, column=3, sticky="e", padx=4, pady=4)
        ttk.Combobox(settings, textvariable=self.baud, values=("115200",), width=12).grid(
            row=0, column=4, padx=4, pady=4)

        ttk.Label(settings, text="نشانی پل برنامه").grid(row=1, column=0, sticky="e", padx=4, pady=4)
        ttk.Entry(settings, textvariable=self.bridge_url).grid(
            row=1, column=1, columnspan=2, sticky="ew", padx=4, pady=4)
        ttk.Label(settings, text="مدت (ثانیه)").grid(row=1, column=3, sticky="e", padx=4, pady=4)
        ttk.Entry(settings, textvariable=self.duration_var, width=12).grid(
            row=1, column=4, padx=4, pady=4)

        ttk.Label(settings, text="پوشهٔ گزارش").grid(row=2, column=0, sticky="e", padx=4, pady=4)
        ttk.Entry(settings, textvariable=self.out_dir).grid(
            row=2, column=1, columnspan=3, sticky="ew", padx=4, pady=4)
        ttk.Button(settings, text="انتخاب…", command=self._choose_directory).grid(
            row=2, column=4, padx=4, pady=4)
        ttk.Label(settings, text="فیلتر MAC (اختیاری)").grid(
            row=3, column=0, sticky="e", padx=4, pady=4)
        ttk.Entry(settings, textvariable=self.mac_filter).grid(
            row=3, column=1, columnspan=4, sticky="ew", padx=4, pady=4)
        ttk.Label(settings, textvariable=self.ports_status, wraplength=950).grid(
            row=4, column=0, columnspan=5, sticky="e", padx=4, pady=(2, 4))

        actions = ttk.Frame(outer)
        actions.pack(fill="x", pady=(0, 8))
        self.start_button = ttk.Button(actions, text="شروع ثبت", command=self._start)
        self.start_button.pack(side="right", padx=4)
        self.stop_button = ttk.Button(
            actions, text="توقف", command=self._stop, state="disabled")
        self.stop_button.pack(side="right", padx=4)
        ttk.Label(actions, textvariable=self.status_var).pack(side="left", padx=8)

        statuses = ttk.Frame(outer)
        statuses.pack(fill="x", pady=(0, 8))
        for value in (self.laptop_status, self.serial_status, self.app_status):
            ttk.Label(statuses, textvariable=value, relief="groove", padding=8).pack(
                side="right", fill="x", expand=True, padx=3)

        frame = ttk.LabelFrame(outer, text="رخدادهای تازه (زمان UTC)", padding=6)
        frame.pack(fill="both", expand=True)
        columns = ("utc", "source", "event", "mac", "rssi", "gateway", "detail")
        self.table = ttk.Treeview(frame, columns=columns, show="headings", height=18)
        labels = {
            "utc": "زمان UTC", "source": "منبع", "event": "رخداد",
            "mac": "MAC", "rssi": "RSSI", "gateway": "گیت‌وی",
            "detail": "جزئیات",
        }
        widths = {"utc": 190, "source": 105, "event": 100, "mac": 145,
                  "rssi": 60, "gateway": 100, "detail": 330}
        for column in columns:
            self.table.heading(column, text=labels[column])
            self.table.column(column, width=widths[column],
                              anchor="e", stretch=column == "detail")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(side="right", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        self.table.tag_configure("error", foreground="#b42318")

        ttk.Label(
            outer,
            text="USB لازم است کابل دیتادار باشد. گزارش با زمان UTC در دو فایل CSV و JSONL ذخیره می‌شود.",
        ).pack(anchor="e", pady=(8, 0))

    def _refresh_ports(self) -> None:
        ports, error = trace.list_serial_ports()
        devices = [device for device, _ in ports]
        self.port_box["values"] = devices
        if self.port.get() not in devices:
            self.port.set(devices[0] if devices else "")
        if error == "pyserial_missing":
            self.ports_status.set(
                "کتابخانهٔ pyserial نصب نیست؛ پیش‌نیاز ابزار را نصب و دوباره اجرا کنید.")
        elif error == "no_ports":
            self.ports_status.set(
                "هیچ پورت سریالی پیدا نشد. کابل دیتادار و درایور USB-Serial را بررسی "
                "کنید؛ پس از اتصال دوباره، پورت‌ها را تازه‌سازی کنید.")
        elif error:
            self.ports_status.set(
                f"خواندن پورت‌ها ناموفق بود ({error})؛ اتصال USB و درایور را بررسی کنید.")
        else:
            descriptions = "، ".join(
                f"{device} ({description})" if description else device
                for device, description in ports)
            self.ports_status.set(f"پورت‌های شناسایی‌شده: {descriptions}")

    def _choose_directory(self) -> None:
        selected = filedialog.askdirectory(initialdir=self.out_dir.get() or None)
        if selected:
            self.out_dir.set(selected)

    def _start(self) -> None:
        if self.writer is not None:
            return
        try:
            self.duration = int(self.duration_var.get())
            if not 1 <= self.duration <= 86400:
                raise ValueError
            baud = int(self.baud.get())
        except ValueError:
            messagebox.showerror("تنظیم نامعتبر", "مدت یا سرعت سریال معتبر نیست.")
            return
        if not self.out_dir.get().strip():
            messagebox.showerror("پوشهٔ گزارش", "پوشهٔ ذخیره را انتخاب کنید.")
            return
        serial_port = self.port.get().strip()
        if not serial_port:
            messagebox.showerror(
                "پورت USB", "پورت COM گیت‌وی را انتخاب کنید تا لاگ ESP32 هم ثبت شود.")
            return
        mac_filter_text = self.mac_filter.get().strip()
        target_macs = set()
        if mac_filter_text:
            parts = [part.strip() for part in mac_filter_text.split(",")]
            target_macs = {trace.normal_mac(part) for part in parts}
            if "" in target_macs:
                messagebox.showerror(
                    "فیلتر MAC", "MAC را با قالب aa:bb:cc:dd:ee:ff وارد کنید.")
                return

        try:
            self.writer = trace.TraceWriter(
                self.out_dir.get().strip(), on_row=self.events.put)
        except OSError as exc:
            self.writer = None
            messagebox.showerror("ساخت گزارش", f"پوشهٔ گزارش باز نشد: {exc}")
            return

        self.stop_event = threading.Event()
        self.started_at = trace.now_monotonic()
        self.tasks = []
        self.table.delete(*self.table.get_children())
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.status_var.set("در حال ثبت…")
        self.laptop_status.set("بلوتوث لپ‌تاپ: در حال راه‌اندازی")
        self.serial_status.set("USB گیت‌وی: در حال اتصال")
        self.app_status.set("برنامه: در حال بررسی")

        try:
            ble_task = trace.run_laptop_ble(self.writer, 5.0, target_macs)
            if ble_task is not None:
                self.tasks.append(ble_task)
            serial_task = trace.run_esp32_serial(
                self.writer, serial_port, baud)
            if serial_task is not None:
                self.tasks.append(serial_task)
        except Exception as exc:
            self._add_event({
                "utc": trace.utc_now(), "source": "trace",
                "event": "start_failed", "mac": "", "rssi": None,
                "gateway": "", "detail": type(exc).__name__,
            })
            self._stop()
            return

        self.bridge_thread = threading.Thread(
            target=trace.run_bridge_trace,
            args=(self.writer, self.bridge_url.get().strip(), 0.5,
                  self.stop_event),
            name="application-trace",
            daemon=True,
        )
        self.bridge_thread.start()
        self.writer.write(
            "trace", "started",
            detail=f"duration_s={self.duration} serial_port={serial_port}",
        )
        self.root.after(250, self._check_duration)

    def _check_duration(self) -> None:
        if self.writer is None:
            return
        elapsed = trace.now_monotonic() - self.started_at
        remaining = max(0, int(self.duration - elapsed))
        self.status_var.set(f"در حال ثبت — مانده: {remaining} ثانیه")
        if remaining <= 0:
            self._stop()
        else:
            self.root.after(250, self._check_duration)

    def _stop(self) -> None:
        writer = self.writer
        if writer is None:
            return
        if self.stop_event is not None:
            self.stop_event.set()
        for task in self.tasks:
            task.stop.set()
        for task in self.tasks:
            task.thread.join(timeout=3)
        bridge_thread = getattr(self, "bridge_thread", None)
        if bridge_thread is not None:
            bridge_thread.join(timeout=3)
        writer.write("trace", "stopped")
        writer.close()
        self.writer = None
        self.tasks = []
        self.start_button.configure(state="normal")
        self.stop_button.configure(state="disabled")
        self.status_var.set(
            f"گزارش ذخیره شد: {writer.csv_path.name} و {writer.jsonl_path.name}")

    def _add_event(self, row: dict) -> None:
        source = {
            "laptop_ble": "بلوتوث لپ‌تاپ",
            "esp32_serial": "ESP32 USB",
            "application": "برنامه",
            "trace": "ثبت",
        }.get(row.get("source"), row.get("source", ""))
        values = (
            row.get("utc", ""), source, row.get("event", ""),
            row.get("mac", ""), "" if row.get("rssi") is None else row.get("rssi"),
            row.get("gateway", ""), row.get("detail", ""),
        )
        tags = ("error",) if row.get("event") in (
            "unavailable", "scan_failed", "open_failed", "bridge_unavailable",
            "start_failed",
        ) else ()
        self.table.insert("", "end", values=values, tags=tags)
        children = self.table.get_children()
        if len(children) > 500:
            self.table.delete(children[0])
        self.table.yview_moveto(1)

        event = row.get("event")
        if row.get("source") == "laptop_ble":
            self.laptop_status.set(f"بلوتوث لپ‌تاپ: {event}")
        elif row.get("source") == "esp32_serial":
            self.serial_status.set(f"USB گیت‌وی: {event}")
        elif row.get("source") == "application":
            self.app_status.set(f"برنامه: {event}")

    def _drain_events(self) -> None:
        while True:
            try:
                row = self.events.get_nowait()
            except queue.Empty:
                break
            self._add_event(row)
        self.root.after(150, self._drain_events)

    def _close(self) -> None:
        self._stop()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    VisibilityTraceApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
