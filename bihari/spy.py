"""
Module 1: THE SPY — Telemetry Harvester.

Captures foreground window info (app name, window title) via win32 APIs
and tracks keyboard velocity metrics (typing speed, backspace rate) via pynput.

Privacy guarantees:
  - Never logs individual keystrokes — only increments numerical counters.
  - All data passes through PrivacyFilter before entering the event pipeline.
"""

import time
import re
import datetime
import threading
import collections
from queue import Queue
from typing import Optional

import logging

try:
    from pynput import keyboard as _pynput_kb
except Exception:
    _pynput_kb = None

logger = logging.getLogger(__name__)


class TelemetryEvent:
    """Immutable snapshot of the user's current state at a point in time."""

    __slots__ = (
        "app_name",
        "window_title",
        "typing_speed",
        "backspace_count",
        "backspace_rate",
        "window_switches_3min",
        "timestamp",
        "trigger_reason",
        "hour_of_day",
        "session_minutes",
        "dwell_minutes",
        "hwnd",
        "previous_app",
        "is_user_active",
    )

    def __init__(self, **kwargs):
        defaults = {
            "app_name": "",
            "window_title": "",
            "typing_speed": 0,
            "backspace_count": 0,
            "backspace_rate": 0.0,
            "window_switches_3min": 0,
            "timestamp": 0.0,
            "trigger_reason": "",
            "hour_of_day": 0,
            "session_minutes": 0.0,
            "dwell_minutes": -1.0,
            "hwnd": 0,
            "previous_app": "",
            "is_user_active": False,
        }
        for k, default_val in defaults.items():
            object.__setattr__(self, k, kwargs.get(k, default_val))

    def __repr__(self):
        return (
            f"TelemetryEvent(app={self.app_name!r}, title={self.window_title!r}, "
            f"speed={self.typing_speed}, bs_rate={self.backspace_rate:.2f}, "
            f"switches={self.window_switches_3min}, trigger={self.trigger_reason!r}, "
            f"hour={self.hour_of_day}, session={self.session_minutes}, dwell={self.dwell_minutes})"
        )


class KeyboardTracker:
    """
    Tracks typing velocity without ever logging individual keys.

    Maintains two rolling deques of timestamps:
      - Total keystroke timestamps (for chars/min calculation)
      - Backspace key timestamps (for frustration/rage detection)
    """

    def __init__(self, window_seconds: int = 30):
        self.window_seconds = window_seconds
        self._strokes: collections.deque = collections.deque()
        self._backspaces: collections.deque = collections.deque()
        self._last_activity_ts: float = time.monotonic()
        self._lock = threading.Lock()

    def on_key_press(self, key):
        """
        Callback for pynput Listener.
        Only records the *timestamp* of the event — never the key identity.
        Exception: we check if the key IS backspace to increment that counter,
        but we never store which non-backspace key was pressed.
        """
        now = time.monotonic()
        cutoff = now - self.window_seconds
        is_backspace = bool(_pynput_kb is not None and key == _pynput_kb.Key.backspace)

        with self._lock:
            self._last_activity_ts = now
            self._strokes.append(now)
            if is_backspace:
                self._backspaces.append(now)

            # Prune old entries
            while self._strokes and self._strokes[0] < cutoff:
                self._strokes.popleft()
            while self._backspaces and self._backspaces[0] < cutoff:
                self._backspaces.popleft()

    def on_mouse_activity(self, *args):
        """Record non-identifying mouse/scroll activity timestamp."""
        with self._lock:
            self._last_activity_ts = time.monotonic()

    def last_activity_age_seconds(self) -> float:
        """Return seconds since last keyboard or mouse/scroll activity."""
        with self._lock:
            return max(0.0, time.monotonic() - self._last_activity_ts)

    def is_user_active(self, window_seconds: float = 30.0) -> bool:
        """Return True if any keyboard, mouse, or scroll activity occurred recently."""
        return self.last_activity_age_seconds() <= window_seconds

    def get_metrics(self) -> dict:
        """Get current typing metrics for the sliding window."""
        now = time.monotonic()
        cutoff = now - self.window_seconds

        with self._lock:
            # Prune stale entries
            while self._strokes and self._strokes[0] < cutoff:
                self._strokes.popleft()
            while self._backspaces and self._backspaces[0] < cutoff:
                self._backspaces.popleft()

            total = len(self._strokes)
            backspaces = len(self._backspaces)

        return {
            "typing_speed": round(total / self.window_seconds * 60),  # chars per minute
            "backspace_count": backspaces,
            "backspace_rate": round(backspaces / total, 2) if total > 0 else 0.0,
        }

    def get_backspace_velocity(self, window_seconds: int = 10) -> int:
        """Get backspace count in a shorter recent window (for spike detection)."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            return sum(1 for t in self._backspaces if t >= cutoff)


class DwellTracker:
    """
    Tracks continuous elapsed dwell time in the active window/app.
    Supports resetting on window switch (default) or appropriately
    preserving dwell counters per active window.
    """

    def __init__(self, preserve_on_switch: bool = False, normalize_titles: bool = False):
        self.preserve_on_switch = preserve_on_switch
        self.normalize_titles = normalize_titles
        self._active_window: Optional[tuple[str, str]] = None
        self._active_start: float = time.monotonic()
        self._accumulated: dict[tuple[str, str], float] = {}

    @staticmethod
    def _normalize_key(app: Optional[str], title: Optional[str], normalize: bool) -> tuple[str, str]:
        a = app.lower() if app else ""
        t = title.lower().strip() if title else ""
        if normalize:
            if any(w in a for w in ("code", "cursor", "devenv", "pycharm", "idea", "sublime", "nvim", "vim", "zed", "terminal", "powershell", "cmd", "wt.exe")):
                return (a, "__work_session__")
            if t:
                # Strip dirty-buffer markers (●, *) and unread notification badges ((1), [2])
                t = re.sub(r"^[●•*\s]+", "", t)
                t = re.sub(r"^\(\d+\)\s*", "", t)
        return (a, t)

    def switch_window(self, app: Optional[str], title: Optional[str], now: Optional[float] = None) -> float:
        """
        Record an active window switch.
        Resets or appropriately preserves continuous dwell counters.
        """
        if now is None:
            now = time.monotonic()
        win_key = self._normalize_key(app, title, self.normalize_titles)
        if self._active_window == win_key:
            return self.get_dwell_minutes(now)

        if self._active_window is not None and self.preserve_on_switch:
            elapsed = max(0.0, now - self._active_start)
            self._accumulated[self._active_window] = self._accumulated.get(self._active_window, 0.0) + elapsed

        self._active_window = win_key
        self._active_start = now
        return self.get_dwell_minutes(now)

    def get_dwell_minutes(self, now: Optional[float] = None) -> float:
        """Get continuous elapsed dwell time in minutes for the active window."""
        if self._active_window is None:
            return 0.0
        if now is None:
            now = time.monotonic()
        elapsed = max(0.0, now - self._active_start)
        if self.preserve_on_switch:
            elapsed += self._accumulated.get(self._active_window, 0.0)
        return round(max(0.0, elapsed) / 60.0, 1)

    def reset(self, app: Optional[str] = None, title: Optional[str] = None, now: Optional[float] = None):
        """Reset dwell counter for active, app-specific, or specified window."""
        if now is None:
            now = time.monotonic()
        if app is not None and title is not None:
            win_key = (app.lower(), title.lower().strip())
            self._accumulated.pop(win_key, None)
            if self._active_window == win_key:
                self._active_start = now
        elif app is not None:
            app_lower = app.lower()
            keys_to_del = [k for k in self._accumulated if k[0] == app_lower]
            for k in keys_to_del:
                self._accumulated.pop(k, None)
            if self._active_window and self._active_window[0] == app_lower:
                self._active_start = now
        else:
            self._accumulated.clear()
            self._active_start = now


class ForegroundMonitor:
    """
    Monitors the foreground window for changes and backspace spikes.

    Emits TelemetryEvent objects into the event queue when:
      1. The foreground window changes (app or title)
      2. Backspace velocity spikes by >50% in a 10-second window

    Uses a settling debounce (poll_interval) to avoid flooding on rapid alt-tabs.
    """

    def __init__(
        self,
        event_queue: Queue,
        privacy_filter,
        keyboard_tracker: KeyboardTracker,
        poll_interval_ms: int = 500,
        idle_timeout_seconds: int = 300,
        dwell_tracker: Optional[DwellTracker] = None,
    ):
        self.queue = event_queue
        self.privacy = privacy_filter
        self.keyboard = keyboard_tracker
        self.poll_interval = poll_interval_ms / 1000.0
        self.idle_timeout = idle_timeout_seconds
        self._running = False
        self.dwell_tracker = dwell_tracker or DwellTracker(preserve_on_switch=True, normalize_titles=True)

        # Window switch history: deque of (monotonic_timestamp, app_name)
        self._switch_history: collections.deque = collections.deque(maxlen=50)
        self._last_app = ""
        self._previous_app = ""
        self._last_title = ""
        self._last_event_time = time.monotonic()
        self._last_idle_emit_time = 0.0
        
        self._session_start = time.monotonic()
        self._current_app_start = time.monotonic()

        # Backspace spike detection
        self._last_backspace_velocity = 0

    def _get_foreground_info(self) -> Optional[tuple[str, str, int]]:
        """
        Get (exe_name, window_title, hwnd) of the foreground window.

        Returns None on failure — handles the race condition where a window
        is destroyed between GetForegroundWindow() and GetWindowText(),
        as well as UAC-elevated processes that block title reading.
        """
        try:
            import win32gui
            import win32process
            import psutil

            hwnd = win32gui.GetForegroundWindow()
            if not hwnd:
                return None

            title = win32gui.GetWindowText(hwnd)
            _, pid = win32process.GetWindowThreadProcessId(hwnd)

            if pid <= 0:
                return None

            try:
                proc = psutil.Process(pid)
                exe = proc.name()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                # Elevated process or gone — return with empty name
                exe = "unknown.exe"

            return exe, title, hwnd

        except Exception as e:
            # win32gui can throw pywintypes.error on window destruction race
            logger.debug(f"Foreground info failed: {e}")
            return None

    def _count_switches_in_window(self, seconds: int = 180) -> int:
        """Count window switches in the last N seconds."""
        cutoff = time.monotonic() - seconds
        return sum(1 for ts, _ in self._switch_history if ts >= cutoff)

    def _emit_event(self, app: str, title: str, trigger: str, hwnd: int = 0):
        """Build and enqueue a TelemetryEvent."""
        metrics = self.keyboard.get_metrics()
        hour_of_day = datetime.datetime.now().hour
        session_minutes = round((time.monotonic() - self._session_start) / 60.0, 1)
        dwell_minutes = self.dwell_tracker.get_dwell_minutes()
        event = TelemetryEvent(
            app_name=app,
            window_title=title,
            typing_speed=metrics["typing_speed"],
            backspace_count=metrics["backspace_count"],
            backspace_rate=metrics["backspace_rate"],
            window_switches_3min=self._count_switches_in_window(180),
            timestamp=time.time(),
            trigger_reason=trigger,
            hour_of_day=hour_of_day,
            session_minutes=session_minutes,
            dwell_minutes=dwell_minutes,
            hwnd=hwnd,
            previous_app=self._previous_app,
            is_user_active=self.keyboard.is_user_active(30.0),
        )
        # Non-blocking put — drop if queue is full rather than blocking the monitor
        if not self.queue.full():
            self.queue.put(event)
            logger.debug(f"Emitted: {event}")
        self._last_event_time = time.monotonic()

    def run(self):
        """
        Main polling loop. Runs as a daemon thread.

        Fires events on:
          - Window change (app or title changed)
          - Backspace spike (>50% increase in 10s window)
        """
        try:
            from .tray import ensure_default_desktop
            ensure_default_desktop()
        except Exception:
            pass

        self._running = True
        logger.info("Foreground monitor started.")

        while self._running:
            info = self._get_foreground_info()
            if info is None:
                # Session locked or no active window
                time.sleep(self.poll_interval)
                continue

            app_raw, title_raw, hwnd = info
            app, title = self.privacy.sanitize(app_raw, title_raw)
            trigger = None
            now_mono = time.monotonic()

            # Trigger 1: Window changed
            if app != self._last_app or title != self._last_title:
                self._switch_history.append((now_mono, app))
                self.dwell_tracker.switch_window(app, title)
                self._current_app_start = now_mono
                if self._last_app and self._last_app.lower() != app.lower():
                    self._previous_app = self._last_app
                self._last_app = app
                self._last_title = title
                trigger = "window_change"

            # Trigger 2: Backspace spike (>50% increase in 10s window)
            current_bv = self.keyboard.get_backspace_velocity(window_seconds=10)
            if self._last_backspace_velocity > 2 and current_bv > self._last_backspace_velocity * 1.5:
                trigger = "backspace_spike"
            self._last_backspace_velocity = current_bv

            # Trigger 3: Idle heartbeat when inactive >= idle_timeout_seconds
            if trigger is None and self.idle_timeout > 0:
                idle_age = self.keyboard.last_activity_age_seconds()
                if idle_age >= self.idle_timeout and (now_mono - self._last_idle_emit_time) >= self.idle_timeout:
                    self._last_idle_emit_time = now_mono
                    trigger = "idle_heartbeat"

            # Trigger 4: Active dwell tick (emit every 15s while user remains in window)
            if trigger is None:
                elapsed = now_mono - self._last_event_time
                if elapsed >= 15.0:
                    trigger = "dwell_tick"

            if trigger:
                self._emit_event(app, title, trigger, hwnd=hwnd)

            time.sleep(self.poll_interval)

        logger.info("Foreground monitor stopped.")

    def stop(self):
        """Signal the monitor loop to exit."""
        self._running = False
