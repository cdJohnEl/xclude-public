"""Reads on-screen text in a separate, low-priority process.

Text reading (EasyOCR) is the heaviest job and can take a few seconds on a slow PC.
In the same process it competed with the image check for the CPU and could slow an
image block past 3 seconds. In its own process with "below normal" priority,
Windows always lets the image check run first, and text reading uses what's left.
"""
import logging
import multiprocessing as mp
import sys
import threading
from typing import List, Optional, Sequence, Tuple

log = logging.getLogger("xclude")

Hit = Tuple[str, Optional[Tuple[int, int]]]
BELOW_NORMAL_PRIORITY_CLASS = 0x4000


def _lower_priority() -> None:
    if sys.platform == "win32":
        import ctypes

        k32 = ctypes.windll.kernel32
        k32.SetPriorityClass(k32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS)
    else:
        import os

        try:
            os.nice(10)
        except OSError:
            pass


def _worker_main(conn, ocr_max_width: int) -> None:
    _lower_priority()
    from PIL import Image

    import mss
    from moderator import ContentModerationEngine

    engine = ContentModerationEngine(ocr_max_width=ocr_max_width)
    with mss.MSS() as sct:
        conn.send("ready")
        while True:
            try:
                monitors = conn.recv()
            except EOFError:
                break
            if monitors is None:
                break
            try:
                results: List[List[Hit]] = []
                for mon in monitors:
                    raw = sct.grab(mon)
                    img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
                    results.append(engine.locate_banned_text(img))
                conn.send(("ok", results))
            except Exception as exc:  # report, keep serving
                conn.send(("error", repr(exc)))


class OcrWorker:
    """Parent-side handle. scan(monitors) returns one hit list per monitor."""

    def __init__(self, ocr_max_width: int = 1920, start_timeout: float = 300.0):
        ctx = mp.get_context("spawn")
        self._conn, child = ctx.Pipe()
        self._proc = ctx.Process(target=_worker_main, args=(child, ocr_max_width),
                                 name="xclude-text-reader", daemon=True)
        self._proc.start()
        child.close()
        self._lock = threading.Lock()
        if not self._conn.poll(start_timeout) or self._conn.recv() != "ready":
            self.close()
            raise RuntimeError("text reader process did not start")

    @property
    def alive(self) -> bool:
        return self._proc.is_alive()

    def scan(self, monitors: Sequence[dict], timeout: float = 60.0) -> List[List[Hit]]:
        with self._lock:
            self._conn.send([dict(m) for m in monitors])
            if not self._conn.poll(timeout):
                raise TimeoutError("text reader took too long")
            status, payload = self._conn.recv()
        if status != "ok":
            raise RuntimeError(f"text reader failed: {payload}")
        return payload

    def close(self) -> None:
        try:
            self._conn.send(None)
        except Exception:
            pass
        self._proc.join(timeout=3)
        if self._proc.is_alive():
            self._proc.terminate()
