"""Background document processor.

Run one or more of these beside the API when PROCESS_INLINE=false:

    python -m app.worker

Each worker claims queued files with FOR UPDATE SKIP LOCKED, so several can run
safely. It works in the system tenant context because it serves every church;
it only ever reads the file it has claimed and writes results for that file's
own organisation.

It also runs the reminder scheduler once an hour (REMINDER_INTERVAL_SECONDS).
Reminders are recorded in reminder_log, so running it on several workers is safe.
"""
import logging
import os
import signal
import time

from app.db import system_session
from app.documents.pipeline import process_queued
from app.services import reminders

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
    interval = float(os.environ.get("REMINDER_INTERVAL_SECONDS", "3600"))
    next_reminders = 0.0
    while not _stop:
        if time.monotonic() >= next_reminders:
            try:
                with system_session() as db:
                    sent = reminders.run(db)
                log.info("Reminder run sent %s reminder(s)", sent)
            except Exception:  # never let a reminder failure stop document processing
                log.exception("Reminder run failed")
            next_reminders = time.monotonic() + interval
        with system_session() as db:
            n = process_queued(db)
        if not n:
            time.sleep(poll_seconds)
    log.info("Document worker stopped")


if __name__ == "__main__":
    main()
