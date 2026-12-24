"""One process-wide budget for registration and login Argon2id work."""

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore

from app.errors import ApiError

# Two reviewed 19 MiB hashes per worker process. Reject excess work before queuing it.
_WORKERS = 2
_slots = BoundedSemaphore(_WORKERS)
_pool = ThreadPoolExecutor(max_workers=_WORKERS, thread_name_prefix="auth-hash")


async def run_hash_work[T, **P](work: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
    if not _slots.acquire(blocking=False):
        raise ApiError(503, "auth_busy", "Please try again shortly.")
    try:
        job = _pool.submit(work, *args, **kwargs)
    except BaseException:
        _slots.release()
        raise
    # Cancellation of the awaiting request cannot release a still-running worker's slot.
    job.add_done_callback(lambda _: _slots.release())
    return await asyncio.wrap_future(job)
