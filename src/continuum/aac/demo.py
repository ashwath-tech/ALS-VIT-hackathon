"""Operator controls for the fictional hackathon demonstration."""

from contextlib import closing
from datetime import date
import os
from pathlib import Path
from time import perf_counter
from queue import Empty, SimpleQueue
import sqlite3
import subprocess
import sys
from threading import Thread
import tkinter as tk
from tkinter import ttk

from ..reporting import ACTIVITY_LABELS, aggregate, save_report, period_bounds
from .runtime import ROOT
from .view import BG, INK, MINT


def report_env():
    """Pass the saved key only to the reporting process."""
    env = os.environ.copy()
    path = ROOT / ".env.gemini"
    if not env.get("GEMINI_API_KEY") and path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.partition("=")
            if sep and name.strip() == "GEMINI_API_KEY" and value.strip():
                env[name.strip()] = value.strip()
                break
    return env


class DemoControls:
    def __init__(self, board, topic):
        self.board = board
        self.topic = topic
        self.panel = None
        self.refresh_id = None
        self.results = SimpleQueue()
        self.busy = False
        bar = tk.Frame(board.root, bg="#101f30", padx=18, pady=10)
        bar.pack(side="top", fill="x", before=board.canvas)
        tk.Label(bar, text="CONTINUUM", fg=MINT, bg="#101f30",
                 font=("TkDefaultFont", 14, "bold")).pack(side="left", padx=(0, 18))
        for label, action in (
            ("Eyes", lambda: self.switch("Eyes")),
            ("Keyboard", lambda: self.switch("Buttons")),
            ("Voice", lambda: self.switch("Voice")),
            ("Simulate cue", self.cue),
            ("Reports", self.open),
            ("Caregiver alerts", lambda: self.open(alerts=True)),
        ):
            tk.Button(bar, text=label, command=action, takefocus=False, padx=10,
                      relief="flat", bg="#23394e", fg=INK,
                      activebackground=MINT, activeforeground=BG).pack(side="left", padx=(0, 6))

    def switch(self, mode):
        b = self.board
        b.root.focus_set()
        if b.c.mode == mode and not b.failed and not b.menu:
            if mode == "Eyes" and b.gaze:
                b.gaze.retry_check(perf_counter())
            return
        b.switch(mode)

    def cue(self):
        self.board.root.focus_set()
        self.board.request_help_prompt(simulated=True)

    def open(self, *, alerts=False):
        if self.panel is not None:
            self.panel.lift()
            self.tabs.select(1 if alerts else 0)
            return
        panel = self.panel = tk.Toplevel(self.board.root)
        panel.title("Continuum | Caregiver")
        panel.geometry("810x610")
        panel.minsize(680, 480)
        panel.transient(self.board.root)
        panel.protocol("WM_DELETE_WINDOW", self.close)
        self.tabs = ttk.Notebook(panel)
        self.tabs.pack(fill="both", expand=True, padx=12, pady=12)
        reports = ttk.Frame(self.tabs, padding=14)
        self.tabs.add(reports, text="Reports & activity")
        alert_tab = ttk.Frame(self.tabs, padding=14)
        self.tabs.add(alert_tab, text="Caregiver alerts")

        bar = ttk.Frame(reports)
        bar.pack(fill="x")
        ttk.Label(bar, text="Report date or month").pack(side="left")
        self.period = tk.StringVar(value=date.today().isoformat())
        ttk.Entry(bar, textvariable=self.period, width=13).pack(side="left", padx=8)
        for label, kind in (("Local report", "local"), ("Gemini summary", "gemini")):
            button = ttk.Button(bar, text=label, command=lambda kind=kind: self.generate(kind))
            button.pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Use current month", command=lambda: self.period.set(
            date.today().strftime("%Y-%m"))).pack(side="left")

        activity = ttk.Frame(reports)
        activity.pack(fill="x", pady=10)
        ttk.Label(activity, text="Confirmed activity").pack(side="left")
        self.activity = tk.StringVar(value=next(iter(ACTIVITY_LABELS.values())))
        ttk.Combobox(activity, textvariable=self.activity, values=list(ACTIVITY_LABELS.values()),
                     state="readonly", width=21).pack(side="left", padx=8)
        self.volume = tk.StringVar()
        ttk.Entry(activity, textvariable=self.volume, width=6).pack(side="left")
        ttk.Label(activity, text="mL (optional)").pack(side="left", padx=5)
        ttk.Button(activity, text="Save", command=self.log_activity).pack(side="left", padx=5)

        self.status = tk.StringVar(value="Local report uses this demo session. Gemini uses fictional fixtures.")
        ttk.Label(reports, textvariable=self.status, wraplength=720).pack(fill="x", pady=(0, 8))
        reader = ttk.Frame(reports)
        reader.pack(fill="both", expand=True)
        self.report_text = tk.Text(reader, wrap="word", bg=BG, fg=INK, padx=14, pady=12,
                                   font=("TkDefaultFont", 12), state="disabled")
        scroll = ttk.Scrollbar(reader, command=self.report_text.yview)
        self.report_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.report_text.pack(side="left", fill="both", expand=True)

        ttk.Label(alert_tab, text="ntfy · Fictional demo alerts", font=("TkDefaultFont", 14, "bold")).pack(anchor="w")
        ttk.Label(alert_tab, text="Use the exact topic on ntfy.sh and verify receipt on the phone.").pack(anchor="w", pady=8)
        ttk.Button(alert_tab, text="Copy subscription topic", command=self.copy_topic).pack(anchor="w")
        self.alert_text = tk.StringVar()
        ttk.Label(alert_tab, textvariable=self.alert_text, justify="left").pack(anchor="w", pady=12)
        ttk.Button(alert_tab, text="Send demo Help alert", command=self.send_alert).pack(anchor="w")
        self.tabs.select(1 if alerts else 0)
        self.refresh()
        panel.focus_set()

    def copy_topic(self):
        if self.topic:
            self.panel.clipboard_clear()
            self.panel.clipboard_append(self.topic)
            self.panel.title("Continuum | ntfy topic copied")

    def send_alert(self):
        # Same focused-board confirmation path as pressing F12.
        self.board.commit(self.board.c.token, 1, emergency=True)

    def log_activity(self):
        labels = {label: kind for kind, label in ACTIVITY_LABELS.items()}
        activity = labels[self.activity.get()]
        detail = {"activity": activity}
        try:
            if self.volume.get().strip():
                amount = int(self.volume.get())
                if activity != "WATER_CONSUMED" or amount <= 0:
                    raise ValueError
                detail["quantity_ml"] = amount
            self.board.journal.record("ACTIVITY_CONFIRMED", None, **detail)
        except ValueError:
            self.status.set("Enter a positive whole number of mL for water only.")
        except sqlite3.Error:
            self.status.set("Activity could not be saved.")
        else:
            self.volume.set("")
            self.status.set("Confirmed activity saved to this demo journal.")

    def generate(self, kind):
        if self.busy:
            return
        period = self.period.get().strip()
        try:
            period_bounds(period)
        except ValueError:
            self.status.set("Enter a date as YYYY-MM-DD or a month as YYYY-MM.")
            return
        self.busy = True
        self.status.set("Generating report…")
        Thread(target=self.report, args=(kind, period), daemon=True).start()

    def report(self, kind, period):
        try:
            if kind == "gemini":
                result = subprocess.run(
                    [sys.executable, ROOT / "run_reports.py", "--demo", "report", period, "--gemini"],
                    env=report_env(), capture_output=True, encoding="utf-8", errors="replace",
                    timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                text = result.stdout.strip()
                status = "Gemini summary saved." if not result.returncode else (
                    result.stderr.strip().splitlines()[-1] if result.stderr.strip() else
                    "Gemini unavailable. Use Local report.")
            else:
                journal = self.board.journal
                with closing(sqlite3.connect(journal.path)) as db:
                    summary = aggregate(db, period, fictional=journal.demo)
                    output = ROOT / "data/testing/session-reports" / Path(journal.path).stem
                    text = save_report(db, summary, output)
                status = f"JSON and HTML saved in {output.relative_to(ROOT)}"
        except (OSError, ValueError, sqlite3.Error, subprocess.TimeoutExpired):
            text, status = "", "Report unavailable. Check connectivity or try Local report."
        self.results.put((text, status))

    def refresh(self):
        if self.panel is None:
            return
        try:
            text, status = self.results.get_nowait()
        except Empty:
            pass
        else:
            self.busy = False
            self.status.set(status)
            self.report_text.configure(state="normal")
            self.report_text.delete("1.0", "end")
            self.report_text.insert("end", text)
            self.report_text.configure(state="disabled")
        b = self.board
        active = b.delivery is not None and b.delivery.process.poll() is None
        lines = ["Publisher active" if active else "Publisher unavailable", b.warning or b.alert]
        try:
            rows = b.journal.db.execute(
                "SELECT kind,status,attempts FROM outbox ORDER BY updated DESC LIMIT 5").fetchall()
        except sqlite3.Error:
            rows = []
        lines.extend(f"{kind.replace('_', ' ').title()} · {status} · attempts {n}"
                     for kind, status, n in rows)
        self.alert_text.set("\n".join(lines))
        self.refresh_id = self.panel.after(400, self.refresh)

    def close(self):
        if self.refresh_id:
            self.panel.after_cancel(self.refresh_id)
        self.panel.destroy()
        self.panel = None
        self.board.root.focus_force()
