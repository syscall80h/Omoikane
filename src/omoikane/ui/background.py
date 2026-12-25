"""Run slow queries without freezing the window."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtWidgets import QApplication

T = TypeVar("T")

_POLL_INTERVAL_MS = 10


def run_in_background(function: Callable[[], T]) -> T:
    """Call `function` in another thread and return its result (or raise its error).

    Meanwhile the interface keeps repainting, so the system doesn't report the
    application as hung, but mouse and keyboard input waits until the end:
    nothing else can start in between.
    """
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(function)
        loop = QEventLoop()
        timer = QTimer()
        timer.timeout.connect(lambda: loop.quit() if future.done() else None)
        timer.start(_POLL_INTERVAL_MS)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        finally:
            timer.stop()
            QApplication.restoreOverrideCursor()
        return future.result()
