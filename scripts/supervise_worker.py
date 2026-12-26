"""Local worker process supervision; PostgreSQL remains the durable queue."""

from __future__ import annotations

import logging
import signal
import subprocess
import sys
import threading
from pathlib import Path

from scripts.seed_dashboard import env

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "data" / "operational" / "investigation_worker.log"


def main() -> None:
    env()
    LOG.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    delay = 1.0
    while not stop.is_set():
        with LOG.open("a", encoding="utf-8") as output:
            child = subprocess.Popen([sys.executable, "-m", "scripts.serve_worker"],
                                     cwd=ROOT, stdout=output, stderr=subprocess.STDOUT)
            logging.info("worker started pid=%s", child.pid)
            while child.poll() is None and not stop.wait(0.5):
                pass
            if stop.is_set():
                if child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()
                break
            logging.error("worker exited code=%s; restart in %.1fs; see %s",
                          child.returncode, delay, LOG)
        stop.wait(delay)
        delay = min(delay * 2, 30.0)


if __name__ == "__main__":
    main()
