"""Interfață grafică pentru Separator voce–instrumental.

Se pornește cu Porneste_Separator.bat (fără fereastră cmd) sau direct:
    .venv\\Scripts\\python.exe gui.py
"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import traceback
from dataclasses import dataclass
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

APP_DIR = Path(__file__).resolve().parent
DEFAULT_RESULTS = APP_DIR / "results"

# Paleta: grafit închis + două culori cu sens. Albastru = voce, chihlimbar = instrumental.
# Aceleași două culori formează bara de progres și butoanele de ascultare.
BG = "#12151C"
SURFACE = "#1B2029"
SURFACE_2 = "#252B37"
LINE = "#2E3543"
TEXT = "#E9ECF3"
MUTED = "#8B93A7"
VOICE = "#4F8CFF"
INSTRUMENTAL = "#F2A33A"
INK = "#0E1220"  # text pe butoane colorate
OK = "#5BCB8A"
ERROR = "#FF7A7A"
DISABLED_BG = "#20252F"
DISABLED_FG = "#5B6377"
FOCUS = "#9DB9FF"
FONT = "Segoe UI"

AUDIO_TYPES = [
    ("Fișiere audio", "*.mp3 *.wav *.flac *.ogg *.m4a"),
    ("Toate fișierele", "*.*"),
]

STATE_TEXT = {
    "waiting": "În așteptare",
    "working": "Se procesează…",
    "done": "Gata",
    "error": "Eroare",
}
STATE_COLOR = {"waiting": MUTED, "working": INSTRUMENTAL, "done": OK, "error": ERROR}

if sys.platform == "win32":
    try:  # text clar pe ecrane cu scalare 125% / 150%
        from ctypes import windll

        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def blend(first: str, second: str, t: float) -> str:
    a = [int(first[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(second[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def shorten(text: str, limit: int = 56) -> str:
    if len(text) <= limit:
        return text
    head = (limit - 1) // 2
    return f"{text[:head]}…{text[-(limit - 1 - head):]}"


def songs(count: int) -> str:
    """„o melodie", „3 melodii", „20 de melodii"."""
    if count == 1:
        return "o melodie"
    remainder = count % 100
    return f"{count} melodii" if 0 < remainder < 20 else f"{count} de melodii"


def open_path(path: Path) -> None:
    """Deschide un folder sau un fișier cu aplicația implicită."""
    if sys.platform == "win32":
        os.startfile(str(path))  # noqa: S606 - doar fișierele generate de program
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


@dataclass
class Item:
    path: Path
    state: str = "waiting"  # waiting | working | done | error
    run_dir: Path | None = None


class FlatButton(tk.Button):
    """Buton plat, cu hover, stare dezactivată vizibilă și inel de focus la tastatură."""

    def __init__(self, parent, text, command, bg, fg=TEXT, bold=False, padx=18, pady=9):
        super().__init__(
            parent,
            text=text,
            command=command,
            font=(FONT, 10, "bold" if bold else "normal"),
            bg=bg,
            fg=fg,
            activebackground=blend(bg, "#FFFFFF", 0.22),
            activeforeground=fg,
            disabledforeground=DISABLED_FG,
            relief="flat",
            bd=0,
            padx=padx,
            pady=pady,
            cursor="hand2",
            highlightthickness=2,
            highlightbackground=parent.cget("bg"),
            highlightcolor=FOCUS,
        )
        self.base_bg = bg
        self.base_fg = fg
        self.enabled = True
        self.bind("<Enter>", lambda _e: self.enabled and self.config(bg=blend(self.base_bg, "#FFFFFF", 0.12)))
        self.bind("<Leave>", lambda _e: self.enabled and self.config(bg=self.base_bg))

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        if enabled:
            self.config(state="normal", bg=self.base_bg, fg=self.base_fg, cursor="hand2")
        else:
            self.config(state="disabled", bg=DISABLED_BG, cursor="arrow")


class GradientBar(tk.Canvas):
    """Bară de progres cu degrade de la culoarea vocii la cea a instrumentalului."""

    def __init__(self, parent, height=8):
        super().__init__(parent, height=height, bg=SURFACE_2, highlightthickness=0, bd=0)
        self.value = 0.0
        self.bind("<Configure>", lambda _e: self._draw())

    def set(self, fraction: float) -> None:
        self.value = max(0.0, min(1.0, fraction))
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        width, height = self.winfo_width(), self.winfo_height()
        filled = int(width * self.value)
        for x in range(0, filled, 4):
            color = blend(VOICE, INSTRUMENTAL, x / max(width - 1, 1))
            self.create_rectangle(x, 0, min(x + 4, filled), height, fill=color, outline=color)


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Separator voce–instrumental")
        self.configure(bg=BG)

        self.items: dict[str, Item] = {}
        self.next_id = 0
        self.last_done: str | None = None
        self.last_dir = APP_DIR
        self.results_dir = DEFAULT_RESULTS
        self.running = False
        self.batch_total = self.batch_ok = self.batch_fail = 0
        self.messages: queue.Queue = queue.Queue()

        self.make_plot = tk.BooleanVar(value=True)
        self.use_bandpass = tk.BooleanVar(value=False)
        self.low_var = tk.StringVar(value="80")
        self.high_var = tk.StringVar(value="12000")
        self.status = tk.StringVar(value="Adaugă una sau mai multe melodii ca să începi.")
        self.target_text = tk.StringVar(value="")

        self._style()
        self._build()
        self._refresh()
        self.update_idletasks()
        width = max(820, self.winfo_reqwidth())
        height = self.winfo_reqheight()
        self.geometry(f"{width}x{height + 40}")
        self.minsize(self.winfo_reqwidth(), height)
        self.after(100, self._poll)
        self.after(50, self._dark_title_bar)

    # ---------- aspect ----------

    def _style(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Songs.Treeview", background=SURFACE, fieldbackground=SURFACE, foreground=TEXT,
            rowheight=34, borderwidth=0, relief="flat", font=(FONT, 10),
        )
        style.layout("Songs.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        style.configure(
            "Songs.Treeview.Heading", background=SURFACE, foreground=MUTED,
            relief="flat", borderwidth=0, font=(FONT, 9),
        )
        style.map("Songs.Treeview", background=[("selected", "#2B3447")], foreground=[("selected", TEXT)])
        style.map("Songs.Treeview.Heading", background=[("active", SURFACE)])
        style.configure(
            "Songs.Vertical.TScrollbar", background=SURFACE_2, troughcolor=SURFACE,
            bordercolor=SURFACE, arrowcolor=MUTED, lightcolor=SURFACE_2, darkcolor=SURFACE_2,
        )
        style.map(
            "Songs.Vertical.TScrollbar",
            background=[("disabled", SURFACE), ("active", "#323A4A")],
            bordercolor=[("disabled", SURFACE)],
            lightcolor=[("disabled", SURFACE)],
            darkcolor=[("disabled", SURFACE)],
            arrowcolor=[("disabled", SURFACE)],
        )
        style.configure(
            "Dark.TCheckbutton", background=SURFACE, foreground=TEXT, font=(FONT, 10),
            focuscolor=SURFACE, indicatorbackground=SURFACE_2, indicatorforeground=INK,
            upperbordercolor=LINE, lowerbordercolor=LINE, padding=4,
        )
        style.map(
            "Dark.TCheckbutton",
            background=[("active", SURFACE)],
            foreground=[("disabled", DISABLED_FG)],
            indicatorbackground=[("selected", VOICE), ("disabled", DISABLED_BG)],
        )

    def _dark_title_bar(self) -> None:
        """Bară de titlu închisă pe Windows 10/11 (dacă nu merge, rămâne cea implicită)."""
        if sys.platform != "win32":
            return
        try:
            import ctypes

            self.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
            value = ctypes.c_int(1)
            for attribute in (20, 19):
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)
                )
        except Exception:
            pass

    def _label(self, parent, text="", fg=TEXT, size=10, bold=False, bg=None, **kw):
        return tk.Label(
            parent, text=text, fg=fg, bg=bg or parent.cget("bg"),
            font=(FONT, size, "bold" if bold else "normal"), **kw,
        )

    def _card(self, **pack) -> tk.Frame:
        card = tk.Frame(self, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        card.pack(padx=28, **pack)
        return card

    def _entry(self, parent, variable) -> tk.Entry:
        return tk.Entry(
            parent, textvariable=variable, width=7, justify="center", font=(FONT, 10),
            bg=SURFACE_2, fg=TEXT, insertbackground=TEXT, relief="flat",
            highlightthickness=1, highlightbackground=LINE, highlightcolor=VOICE,
            disabledbackground=SURFACE, disabledforeground=DISABLED_FG,
        )

    # ---------- construcție ----------

    def _build(self) -> None:
        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=28, pady=(24, 0))
        self._label(head, "Separator voce–instrumental", size=20, bold=True).pack(anchor="w")
        self._label(
            head, "Adaugă melodii și primești vocea și instrumentalul în fișiere separate.", fg=MUTED
        ).pack(anchor="w", pady=(2, 0))

        # lista de melodii
        card = self._card(fill="both", expand=True, pady=(18, 0))
        bar = tk.Frame(card, bg=SURFACE)
        bar.pack(fill="x", padx=14, pady=(14, 8))
        self.add_btn = FlatButton(bar, "+  Adaugă melodii", self.add_files, bg=SURFACE_2, bold=True)
        self.add_btn.pack(side="left")
        self.clear_btn = FlatButton(bar, "Golește lista", self.clear_all, bg=SURFACE, fg=MUTED, padx=12, pady=6)
        self.clear_btn.pack(side="right")
        self.remove_btn = FlatButton(bar, "Scoate selecția", self.remove_selected, bg=SURFACE, fg=MUTED, padx=12, pady=6)
        self.remove_btn.pack(side="right")

        body = tk.Frame(card, bg=SURFACE)
        body.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.tree = ttk.Treeview(
            body, columns=("name", "state"), show="headings", style="Songs.Treeview",
            selectmode="extended", height=5,
        )
        self.tree.heading("name", text="Melodie", anchor="w")
        self.tree.heading("state", text="Stare", anchor="w")
        self.tree.column("name", anchor="w", stretch=True, width=420)
        self.tree.column("state", anchor="w", stretch=False, width=160)
        for state, color in STATE_COLOR.items():
            self.tree.tag_configure(state, foreground=color)
        scroll = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview, style="Songs.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._refresh())
        self.tree.bind("<Delete>", lambda _e: self.remove_selected())
        self.tree.bind("<Double-1>", lambda _e: self.open_run_dir())
        self.empty = self._label(
            body,
            "Nicio melodie încă.\nApasă „Adaugă melodii” și alege unul sau mai multe fișiere audio.",
            fg=MUTED, justify="center",
        )

        # opțiuni
        opts = self._card(fill="x", pady=(12, 0))
        row = tk.Frame(opts, bg=SURFACE)
        row.pack(fill="x", padx=16, pady=(12, 0))
        self.plot_chk = ttk.Checkbutton(row, text="Grafic de comparație", variable=self.make_plot, style="Dark.TCheckbutton")
        self.plot_chk.pack(side="left")
        self.band_chk = ttk.Checkbutton(
            row, text="Filtru trece-bandă (Hz)", variable=self.use_bandpass,
            command=self._toggle_band, style="Dark.TCheckbutton",
        )
        self.band_chk.pack(side="left", padx=(24, 8))
        self.low_entry = self._entry(row, self.low_var)
        self.low_entry.pack(side="left", ipady=3)
        self._label(row, "–", fg=MUTED).pack(side="left", padx=6)
        self.high_entry = self._entry(row, self.high_var)
        self.high_entry.pack(side="left", ipady=3)

        folder = tk.Frame(opts, bg=SURFACE)
        folder.pack(fill="x", padx=16, pady=(8, 0))
        self._label(folder, "Rezultate în", fg=MUTED).pack(side="left")
        self.folder_label = self._label(folder, shorten(str(self.results_dir), 52), anchor="w")
        self.folder_label.pack(side="left", padx=10, fill="x", expand=True)
        self.folder_btn = FlatButton(folder, "Schimbă", self.choose_results, bg=SURFACE_2, padx=12, pady=5)
        self.folder_btn.pack(side="right")
        self._label(
            opts, "Fiecare melodie primește propriul folder, cu numele ei.", fg=MUTED, size=9
        ).pack(anchor="w", padx=18, pady=(4, 12))

        # acțiune principală + progres
        self.start_btn = FlatButton(self, "Separă", self.start, bg=TEXT, fg=INK, bold=True)
        self.start_btn.pack(fill="x", padx=28, pady=(14, 0), ipady=4)
        self.bar = GradientBar(self)
        self.bar.pack(fill="x", padx=28, pady=(14, 0))
        self._label(self, textvariable=self.status, fg=MUTED, bg=BG, anchor="w").pack(fill="x", padx=28, pady=(6, 0))

        # rezultate pentru melodia selectată
        self._label(self, textvariable=self.target_text, fg=MUTED, bg=BG, anchor="w", size=9).pack(
            fill="x", padx=28, pady=(10, 2)
        )
        results = tk.Frame(self, bg=BG)
        results.pack(fill="x", padx=28)
        self.folder_open_btn = FlatButton(results, "Deschide folderul", self.open_run_dir, bg=SURFACE_2)
        self.vocals_btn = FlatButton(results, "Ascultă vocea", lambda: self.open_result("vocals.wav"), bg=VOICE, fg=INK, bold=True)
        self.instr_btn = FlatButton(results, "Ascultă instrumentalul", lambda: self.open_result("instrumental.wav"), bg=INSTRUMENTAL, fg=INK, bold=True)
        for button in (self.folder_open_btn, self.vocals_btn, self.instr_btn):
            button.pack(side="left", padx=(0, 10))

        self.log = tk.Text(
            self, height=6, font=("Consolas", 9), bg="#0F1219", fg="#B8BFD0", relief="flat",
            highlightthickness=1, highlightbackground=LINE, padx=10, pady=8, wrap="word", state="disabled",
        )
        self.log.pack(fill="x", padx=28, pady=(14, 24))
        self._toggle_band()

    # ---------- lista ----------

    def add_files(self) -> None:
        chosen = filedialog.askopenfilenames(
            title="Alege melodiile", filetypes=AUDIO_TYPES, initialdir=str(self.last_dir)
        )
        self.add_paths([Path(name) for name in self.tk.splitlist(chosen)])

    def add_paths(self, paths: list[Path]) -> None:
        known = {item.path.resolve() for item in self.items.values()}
        added = 0
        for path in paths:
            if path.resolve() in known:
                continue
            known.add(path.resolve())
            iid = str(self.next_id)
            self.next_id += 1
            self.items[iid] = Item(path)
            self.tree.insert("", "end", iid=iid, values=(path.name, STATE_TEXT["waiting"]), tags=("waiting",))
            self.tree.see(iid)
            self.last_dir = path.parent
            added += 1
        if added:
            self.status.set(f"Ai adăugat {songs(added)}. Apasă „Separă” ca să începi.")
        self._refresh()

    def remove_selected(self) -> None:
        if self.running:
            return
        for iid in self.tree.selection():
            self.tree.delete(iid)
            self.items.pop(iid, None)
            if self.last_done == iid:
                self.last_done = None
        self._refresh()

    def clear_all(self) -> None:
        if self.running:
            return
        self.tree.delete(*self.tree.get_children())
        self.items.clear()
        self.last_done = None
        self.bar.set(0)
        self.status.set("Adaugă una sau mai multe melodii ca să începi.")
        self._refresh()

    def choose_results(self) -> None:
        chosen = filedialog.askdirectory(title="Alege folderul pentru rezultate", initialdir=str(self.results_dir))
        if chosen:
            self.results_dir = Path(chosen)
            self.folder_label.config(text=shorten(str(self.results_dir), 52))

    def _toggle_band(self) -> None:
        state = "normal" if self.use_bandpass.get() and not self.running else "disabled"
        self.low_entry.config(state=state)
        self.high_entry.config(state=state)

    def _pending(self) -> list[str]:
        return [iid for iid, item in self.items.items() if item.state in ("waiting", "error")]

    def _result_target(self) -> str | None:
        for iid in self.tree.selection():
            if self.items.get(iid) and self.items[iid].state == "done":
                return iid
        if self.last_done in self.items and self.items[self.last_done].state == "done":
            return self.last_done
        return None

    def _set_row(self, iid: str) -> None:
        item = self.items[iid]
        self.tree.item(iid, values=(item.path.name, STATE_TEXT[item.state]), tags=(item.state,))

    def _refresh(self) -> None:
        idle = not self.running
        self.add_btn.set_enabled(idle)
        self.folder_btn.set_enabled(idle)
        self.remove_btn.set_enabled(idle and bool(self.tree.selection()))
        self.clear_btn.set_enabled(idle and bool(self.items))
        checks = ["!disabled"] if idle else ["disabled"]
        self.plot_chk.state(checks)
        self.band_chk.state(checks)
        self._toggle_band()

        pending = self._pending()
        if self.running:
            self.start_btn.config(text="Se procesează…")
            self.start_btn.set_enabled(False)
        elif pending:
            self.start_btn.config(text="Separă melodia" if len(pending) == 1 else f"Separă {songs(len(pending))}")
            self.start_btn.set_enabled(True)
        else:
            self.start_btn.config(text="Separă")
            self.start_btn.set_enabled(False)

        if self.items:
            self.empty.place_forget()
        else:
            self.empty.place(relx=0.5, rely=0.5, anchor="center")
            self.empty.lift()

        target = self._result_target()
        for button in (self.folder_open_btn, self.vocals_btn, self.instr_btn):
            button.set_enabled(target is not None)
        self.target_text.set(f"Rezultate pentru {self.items[target].path.name}" if target else "")

    # ---------- procesare ----------

    def start(self) -> None:
        if self.running:
            return
        jobs = self._pending()
        if not jobs:
            return
        bandpass = None
        if self.use_bandpass.get():
            try:
                low = float(self.low_var.get().replace(",", "."))
                high = float(self.high_var.get().replace(",", "."))
                if not 0 < low < high:
                    raise ValueError
            except ValueError:
                messagebox.showerror("Filtru trece-bandă", "Scrie două numere, cu primul mai mic decât al doilea (de exemplu 80 și 12000).")
                return
            bandpass = (low, high)

        self.running = True
        self.batch_total, self.batch_ok, self.batch_fail = len(jobs), 0, 0
        for iid in jobs:
            self.items[iid].state = "waiting"
            self._set_row(iid)
        self.bar.set(0)
        self._clear_log()
        self.status.set(f"Se procesează {songs(len(jobs))}… poate dura câteva minute.")
        self._refresh()
        job_list = [(iid, self.items[iid].path) for iid in jobs]
        args = (job_list, self.results_dir, bandpass, self.make_plot.get())
        threading.Thread(target=self._worker, args=args, daemon=True).start()

    def _worker(self, jobs, results_dir, bandpass, make_plot) -> None:
        put = self.messages.put
        total = len(jobs)
        try:
            put(("log", "Se încarcă bibliotecile (prima pornire durează mai mult)..."))
            import main as engine  # importat aici ca fereastra să apară imediat
        except Exception:
            put(("fatal", traceback.format_exc()))
            return

        for position, (iid, path) in enumerate(jobs):
            put(("item", iid, "working", None))
            put(("log", f"\n[{position + 1}/{total}] {path.name}"))
            try:
                run_dir = engine.process_file(
                    path, results_dir, bandpass=bandpass, make_plot=make_plot,
                    log=lambda text: put(("log", text)),
                    progress=lambda value, p=position: put(("progress", (p + value) / total)),
                )
                put(("item", iid, "done", run_dir))
            except Exception as error:
                expected = isinstance(error, (FileNotFoundError, ValueError, RuntimeError))
                if expected:
                    put(("log", f"Eroare: {error}"))
                else:
                    put(("log", f"Eroare: nu am putut citi fișierul ca audio ({type(error).__name__})."))
                    put(("log", traceback.format_exc()))
                put(("item", iid, "error", None))
        put(("finished",))

    def _poll(self) -> None:
        try:
            while True:
                kind, *payload = self.messages.get_nowait()
                if kind == "log":
                    self._log(payload[0])
                elif kind == "progress":
                    self.bar.set(payload[0])
                elif kind == "item":
                    self._on_item(*payload)
                elif kind == "finished":
                    self._on_finished()
                elif kind == "fatal":
                    self._on_fatal(payload[0])
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _on_item(self, iid: str, state: str, run_dir: Path | None) -> None:
        item = self.items.get(iid)
        if item is None:
            return
        item.state = state
        if state == "working":
            position = self.batch_ok + self.batch_fail + 1
            self.status.set(f"Se procesează {position}/{self.batch_total}: {item.path.name}")
        elif state == "done":
            item.run_dir = run_dir
            self.last_done = iid
            self.batch_ok += 1
        elif state == "error":
            self.batch_fail += 1
        self._set_row(iid)
        self._refresh()

    def _on_finished(self) -> None:
        self.running = False
        self.bar.set(1.0)
        if self.batch_fail:
            self.status.set(f"Gata: {self.batch_ok} separate, {self.batch_fail} cu eroare. Detaliile sunt în jurnal.")
        else:
            self.status.set(f"Gata! Am separat {songs(self.batch_ok)}. Adaugă altele ca să continui.")
        self._refresh()

    def _on_fatal(self, details: str) -> None:
        self.running = False
        self._log(details)
        self.status.set("Nu s-au putut încărca bibliotecile. Detaliile sunt în jurnal.")
        self._refresh()
        messagebox.showerror("Pornirea a eșuat", "Nu s-au putut încărca bibliotecile audio. Verifică jurnalul din fereastră.")

    # ---------- rezultate ----------

    def open_run_dir(self) -> None:
        target = self._result_target()
        if target and self.items[target].run_dir:
            open_path(self.items[target].run_dir)

    def open_result(self, name: str) -> None:
        target = self._result_target()
        if target and self.items[target].run_dir:
            open_path(self.items[target].run_dir / name)

    # ---------- jurnal ----------

    def _log(self, text: str) -> None:
        self.log.config(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def _clear_log(self) -> None:
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        self.log.config(state="disabled")


def run() -> None:
    try:
        App().mainloop()
    except Exception:
        # Fără consolă (pythonw) o eroare ar fi invizibilă, așa că o salvăm într-un fișier.
        (APP_DIR / "gui_error.log").write_text(traceback.format_exc(), encoding="utf-8")
        raise


if __name__ == "__main__":
    run()