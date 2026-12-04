"""
Minimal native Tkinter Settings dialog for Vihara / Becoming a Bihari.
Persists overrides to %LOCALAPPDATA%\\Vihara\\config.toml and hot-reloads live components.
"""

import copy
import logging
import tkinter as tk
from typing import Any, Callable, Optional

from .config import get_user_config_path, save_user_config

logger = logging.getLogger(__name__)


class SettingsDialog:
    """Modal-free, dark-themed Tkinter settings window opened from the system tray."""

    BG = "#0B1B2B"
    PANEL_BG = "#162638"
    FG = "#E2E8F0"
    MUTED = "#94A3B8"
    ACCENT = "#3B82F6"
    ENTRY_BG = "#0F2236"

    def __init__(
        self,
        root: tk.Tk,
        cfg: dict[str, Any],
        on_save: Optional[Callable[[dict[str, Any]], None]] = None,
    ):
        self.root = root
        self.cfg = cfg
        self.on_save = on_save
        self._win: Optional[tk.Toplevel] = None

    def show(self) -> None:
        """Open or focus the settings window on the main Tk thread."""
        if self._win is not None:
            try:
                if self._win.winfo_exists():
                    self._win.lift()
                    self._win.focus_force()
                    return
            except tk.TclError:
                self._win = None

        win = tk.Toplevel(self.root)
        self._win = win
        win.title("Vihara — Settings")
        win.configure(bg=self.BG)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)

        container = tk.Frame(win, bg=self.BG, padx=16, pady=14)
        container.pack(fill="both", expand=True)

        tk.Label(
            container,
            text="Settings",
            fg=self.FG,
            bg=self.BG,
            font=("Segoe UI", 13, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 8))

        # ── Section 1: Privacy & Network ──
        sec_priv = self._section(container, "Privacy & Network")
        self._var_online = tk.BooleanVar(value=bool(self.cfg.get("fetcher", {}).get("online_fetch", False)))
        tk.Checkbutton(
            sec_priv,
            text="Allow online meme search (sends queries to Reddit when local pack has no match)",
            variable=self._var_online,
            fg=self.FG,
            bg=self.PANEL_BG,
            selectcolor=self.ENTRY_BG,
            activebackground=self.PANEL_BG,
            activeforeground=self.FG,
            font=("Segoe UI", 9),
            wraplength=400,
            justify="left",
        ).pack(anchor="w", pady=(0, 6))

        self._var_apps = self._labeled_entry(
            sec_priv,
            "Blocked apps (comma-separated):",
            ", ".join(self.cfg.get("privacy", {}).get("blocked_apps", [])),
        )
        self._var_keywords = self._labeled_entry(
            sec_priv,
            "Blocked title keywords (comma-separated):",
            ", ".join(self.cfg.get("privacy", {}).get("blocked_title_keywords", [])),
        )

        # ── Section 2: Cadence & Flow Protection ──
        sec_time = self._section(container, "Cadence & Flow Protection")
        self._var_work_cd = self._labeled_entry(
            sec_time,
            "Work reflection cooldown (seconds):",
            str(self.cfg.get("general", {}).get("meme_cooldown_seconds", 300)),
        )
        self._var_social_cd = self._labeled_entry(
            sec_time,
            "Social feed cooldown (seconds):",
            str(self.cfg.get("general", {}).get("social_cooldown_seconds", 60)),
        )
        self._var_idle = self._labeled_entry(
            sec_time,
            "Idle timeout (seconds):",
            str(self.cfg.get("general", {}).get("idle_timeout_seconds", 300)),
        )

        # ── Section 3: Display & Rotation ──
        sec_disp = self._section(container, "Display & Rotation")
        self._var_duration = self._labeled_entry(
            sec_disp,
            "Overlay duration (ms):",
            str(self.cfg.get("display", {}).get("duration_ms", 4000)),
        )
        self._var_opacity = self._labeled_entry(
            sec_disp,
            "Overlay opacity (0.2 - 1.0):",
            str(self.cfg.get("display", {}).get("opacity", 0.95)),
        )
        self._var_never_repeat = tk.BooleanVar(value=bool(self.cfg.get("general", {}).get("never_repeat", True)))
        tk.Checkbutton(
            sec_disp,
            text="Never repeat memes within cool-off window",
            variable=self._var_never_repeat,
            fg=self.FG,
            bg=self.PANEL_BG,
            selectcolor=self.ENTRY_BG,
            activebackground=self.PANEL_BG,
            activeforeground=self.FG,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(2, 4))
        self._var_cooloff = self._labeled_entry(
            sec_disp,
            "Repeat cool-off (days, 0 = permanent):",
            str(self.cfg.get("general", {}).get("repeat_cooloff_days", 30)),
        )

        self._status_lbl = tk.Label(
            container,
            text=f"Saves to: {get_user_config_path()}",
            fg=self.MUTED,
            bg=self.BG,
            font=("Segoe UI", 8),
            anchor="w",
        )
        self._status_lbl.pack(fill="x", pady=(6, 8))

        btn_row = tk.Frame(container, bg=self.BG)
        btn_row.pack(fill="x")
        tk.Button(
            btn_row,
            text="Cancel",
            command=self.close,
            bg=self.PANEL_BG,
            fg=self.FG,
            relief="flat",
            padx=14,
            pady=5,
            font=("Segoe UI", 9),
        ).pack(side="right", padx=(8, 0))
        tk.Button(
            btn_row,
            text="Save",
            command=self._handle_save,
            bg=self.ACCENT,
            fg="#FFFFFF",
            relief="flat",
            padx=16,
            pady=5,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="right")

        win.update_idletasks()
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        ww, wh = win.winfo_reqwidth(), win.winfo_reqheight()
        win.geometry(f"+{(sw - ww) // 2}+{(sh - wh) // 2}")

    def _section(self, parent: tk.Widget, title: str) -> tk.Frame:
        frame = tk.Frame(parent, bg=self.PANEL_BG, padx=10, pady=8)
        frame.pack(fill="x", pady=(0, 8))
        tk.Label(
            frame,
            text=title,
            fg=self.FG,
            bg=self.PANEL_BG,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))
        return frame

    def _labeled_entry(self, parent: tk.Widget, label: str, initial: str) -> tk.StringVar:
        row = tk.Frame(parent, bg=self.PANEL_BG)
        row.pack(fill="x", pady=2)
        tk.Label(
            row,
            text=label,
            fg=self.MUTED,
            bg=self.PANEL_BG,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(fill="x")
        var = tk.StringVar(value=initial)
        tk.Entry(
            row,
            textvariable=var,
            bg=self.ENTRY_BG,
            fg=self.FG,
            insertbackground=self.FG,
            relief="flat",
            font=("Segoe UI", 9),
            width=54,
        ).pack(fill="x", ipady=3, pady=(1, 2))
        return var

    def _handle_save(self) -> None:
        try:
            work_cd = max(10, int(self._var_work_cd.get().strip()))
            social_cd = max(10, int(self._var_social_cd.get().strip()))
            idle_s = max(30, int(self._var_idle.get().strip()))
            dur_ms = max(1000, int(self._var_duration.get().strip()))
            opacity = max(0.2, min(1.0, float(self._var_opacity.get().strip())))
            cooloff = max(0.0, float(self._var_cooloff.get().strip()))
        except ValueError:
            self._status_lbl.config(text="Invalid number in timing/display fields.", fg="#F87171")
            return

        apps = [a.strip() for a in self._var_apps.get().split(",") if a.strip()]
        keywords = [k.strip() for k in self._var_keywords.get().split(",") if k.strip()]

        updated = copy.deepcopy(self.cfg)
        updated.setdefault("fetcher", {})["online_fetch"] = bool(self._var_online.get())
        updated.setdefault("privacy", {})["blocked_apps"] = apps
        updated["privacy"]["blocked_title_keywords"] = keywords
        updated.setdefault("general", {})["meme_cooldown_seconds"] = work_cd
        updated["general"]["social_cooldown_seconds"] = social_cd
        updated["general"]["idle_timeout_seconds"] = idle_s
        updated["general"]["never_repeat"] = bool(self._var_never_repeat.get())
        updated["general"]["repeat_cooloff_days"] = cooloff
        updated.setdefault("display", {})["duration_ms"] = dur_ms
        updated["display"]["opacity"] = opacity

        save_user_config(updated)
        self.cfg.clear()
        self.cfg.update(updated)
        if self.on_save:
            self.on_save(updated)
        self.close()

    def close(self) -> None:
        if self._win is not None:
            try:
                if self._win.winfo_exists():
                    self._win.destroy()
            except tk.TclError:
                pass
            self._win = None
