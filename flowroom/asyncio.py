"""One dedicated database thread per async context. Handlers run as coroutines."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from time import time

from .store import Store


class AsyncStore:
    def __init__(self, factory=Store, *args, **kwargs):
        self.open = partial(factory, *args, **kwargs)
        self.pool = None

    async def __aenter__(self):
        if self.pool is not None:
            raise RuntimeError("Already open")
        self.pool = ThreadPoolExecutor(max_workers=1)
        try:
            await self._run(self._connect)
        except BaseException:
            await self.__aexit__(None, None, None)
            raise
        return self

    def _connect(self):
        self.store = self.open()

    async def _run(self, fn, *args, **kwargs):
        if self.pool is None:
            raise RuntimeError("Open with async with")
        return await asyncio.get_running_loop().run_in_executor(
            self.pool, partial(fn, *args, **kwargs)
        )

    def _close(self):
        if hasattr(self, "store"):
            self.store.close()
            del self.store

    async def __aexit__(self, *exc):
        pool = self.pool
        if pool is None:
            return
        self.pool = None
        try:
            await asyncio.shield(asyncio.get_running_loop().run_in_executor(pool, self._close))
        finally:
            pool.shutdown(wait=False)

    async def start(self, *args, **kwargs):
        return await self._run(self.store.start, *args, **kwargs)

    async def send(self, *args, **kwargs):
        return await self._run(self.store.send, *args, **kwargs)

    async def get(self, run):
        return await self._run(self.store.get, run)

    async def replay(self, run):
        return await self._run(self.store.replay, run)

    async def inbox(self, seat, *, limit=100):
        return await self._run(self.store.inbox, seat, limit=limit)

    async def work_once(self, handlers, *, clock=time, lease=60, heartbeat=None):
        if heartbeat is not None and not 0 < heartbeat < lease:
            raise ValueError("Heartbeat must fit inside the lease")
        expired = await self._run(self.store.sweep, int(clock()))
        job = await self._run(self.store.claim, int(clock()), seconds=lease)
        if job is None:
            return bool(expired)

        async def deliver():
            await handlers[job["name"]](job["run"], job["token"])

        task = asyncio.create_task(deliver())
        try:
            while (
                heartbeat is not None and not (await asyncio.wait([task], timeout=heartbeat))[0]
            ):
                await self._run(self.store.renew, job, now=int(clock()), seconds=lease)
            try:
                await task
            except Exception:
                await self._run(self.store.settle, job, now=int(clock()), success=False)
                raise
            await self._run(self.store.settle, job, now=int(clock()), success=True)
            return True
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
