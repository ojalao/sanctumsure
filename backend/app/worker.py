"""Background document processor.

Run one or more of these beside the API when PROCESS_INLINE=false:

    python -m app.worker

Each worker claims queued files with FOR UPDATE SKIP LOCKED, so several can run
safely. It works in the system tenant context because it serves every church;
it only ever reads the file it has claimed and writes results for that file's
own organisation.
"""
import logging
import signal
import time

from app.db import system_session
from app.documents.pipeline import process_queued

log = logging.getLogger("sanctumsure.worker")
_stop = False


def _handle(*_):
    global _stop
    _stop = True


def main(poll_seconds: float = 2.0) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    signal.signal(signal.SIGTERM, _handle)
    signal.signal(signal.SIGINT, _handle)
    log.info("Document worker started")
    while not _stop:
        with system_session() as db:
            n = process_queued(db)
        if not n:
            time.sleep(poll_seconds)
    log.info("Document worker stopped")


if __name__ == "__main__":
    main()
