from __future__ import annotations

import logging
import os
import signal
import threading
import time
from typing import Callable

logger = logging.getLogger(__name__)


def parse_parent_pid(raw: str | None) -> int | None:
    """Parse an optional parent PID env var, returning None unless it is an integer > 1."""
    if not raw:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    try:
        pid = int(cleaned)
    except ValueError:
        return None
    return pid if pid > 1 else None


def is_parent_alive(parent_pid: int, initial_ppid: int | None = None) -> bool:
    """Return True while the tracked desktop wrapper process appears alive."""
    if parent_pid <= 1:
        return False
    if initial_ppid is not None and initial_ppid == parent_pid and os.getppid() != parent_pid:
        return False
    try:
        os.kill(parent_pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _clamp_float(raw: str | None, default: float, minimum: float, maximum: float) -> float:
    if not raw or not raw.strip():
        return default
    try:
        val = float(raw.strip())
    except ValueError:
        return default
    return max(minimum, min(maximum, val))


class ParentPidWatchdog:
    """Daemon monitor that cleanly terminates uvicorn if the Tauri parent exits or is force-killed."""

    def __init__(
        self,
        parent_pid: int,
        *,
        poll_interval: float = 1.0,
        shutdown_grace_seconds: float = 5.0,
        on_parent_dead: Callable[[], None] | None = None,
        alive_checker: Callable[[int, int | None], bool] = is_parent_alive,
    ) -> None:
        self.parent_pid = parent_pid
        self.poll_interval = max(0.05, float(poll_interval))
        self.shutdown_grace_seconds = max(0.2, float(shutdown_grace_seconds))
        self._initial_ppid = os.getppid()
        self._alive_checker = alive_checker
        self._on_parent_dead = on_parent_dead
        self._stop_event = threading.Event()
        self._lifespan_stopped = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run_loop,
            name="ppm-parent-watchdog",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._lifespan_stopped.set()
        self._stop_event.set()
        if (
            self._thread is not None
            and self._thread.is_alive()
            and threading.current_thread() is not self._thread
        ):
            self._thread.join(timeout=1.0)

    def _default_shutdown(self) -> None:
        logger.warning(
            "Desktop parent PID %s disappeared; initiating graceful backend shutdown.",
            self.parent_pid,
        )
        try:
            os.kill(os.getpid(), signal.SIGTERM)
        except OSError:
            os._exit(0)
            return

        deadline = time.monotonic() + self.shutdown_grace_seconds
        while time.monotonic() < deadline:
            if self._lifespan_stopped.is_set():
                return
            time.sleep(0.1)

        if not self._lifespan_stopped.is_set():
            logger.error(
                "Backend still running after %ss grace period following parent exit; forcing exit.",
                self.shutdown_grace_seconds,
            )
            os._exit(0)

    def _run_loop(self) -> None:
        while not self._stop_event.wait(self.poll_interval):
            if not self._alive_checker(self.parent_pid, self._initial_ppid):
                if self._on_parent_dead is not None:
                    self._on_parent_dead()
                else:
                    self._default_shutdown()
                return


def start_parent_watchdog_from_env() -> ParentPidWatchdog | None:
    """Start ParentPidWatchdog only when PPM_PARENT_PID is explicitly set (> 1)."""
    parent_pid = parse_parent_pid(os.environ.get("PPM_PARENT_PID"))
    if parent_pid is None:
        return None
    poll_interval = _clamp_float(
        os.environ.get("PPM_PARENT_POLL_INTERVAL"),
        default=1.0,
        minimum=0.05,
        maximum=30.0,
    )
    shutdown_grace = _clamp_float(
        os.environ.get("PPM_PARENT_SHUTDOWN_GRACE_SECONDS"),
        default=5.0,
        minimum=0.2,
        maximum=30.0,
    )
    watchdog = ParentPidWatchdog(
        parent_pid,
        poll_interval=poll_interval,
        shutdown_grace_seconds=shutdown_grace,
    )
    watchdog.start()
    return watchdog
