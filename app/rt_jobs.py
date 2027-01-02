"""Latest visible revision per photo. Pending PP3s live in the project, not the queue."""
import asyncio
from dataclasses import dataclass, field
import threading

from . import rawtherapee, state


@dataclass
class Job:
    head: int
    rev: int
    stop: threading.Event = field(default_factory=threading.Event)
    error: str = ''


class DevelopQueue:
    """Owned by the event loop. Full RT rendering and IO run outside it."""
    def __init__(self, delay=.38):
        self.delay = delay
        self.jobs = {}
        self.tasks = set()

    def track(self, d, notify, *, retry=False):
        doc, head, rev = d['meta']['id'], d['head'], d['rev']
        old = self.jobs.get(doc)
        if old and old.rev > rev:
            return
        pending = rawtherapee.pending(d['state'])
        if old and pending and old.head == head and not (retry and old.error):
            old.rev = rev
            if old.error:
                d['rtError'] = old.error
            return
        if old:
            old.stop.set()
            del self.jobs[doc]
        if not pending:
            return
        job = self.jobs[doc] = Job(head, rev)
        task = asyncio.create_task(self._render(doc, job, notify))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _render(self, doc, job, notify):
        try:
            await asyncio.sleep(self.delay)
            if job.stop.is_set():
                return
            d = await asyncio.to_thread(state.get, doc, resolve=False)
            if d['head'] != job.head or job.stop.is_set():
                return
            await asyncio.to_thread(state.materialize, d, job.stop)
        except asyncio.CancelledError:
            # to_thread translates the worker's concurrent.futures cancellation.
            if job.stop.is_set():
                return
            raise
        except Exception as exc:
            job.error = str(exc)[:300] or 'RawTherapee 显影失败'
        finally:
            if self.jobs.get(doc) is job and not job.error:
                del self.jobs[doc]
        if not job.stop.is_set():
            await notify(dict(event='developed', doc=doc, head=job.head, error=job.error))

    async def close(self):
        for job in self.jobs.values():
            job.stop.set()
        self.jobs.clear()
        await asyncio.gather(*self.tasks, return_exceptions=True)
