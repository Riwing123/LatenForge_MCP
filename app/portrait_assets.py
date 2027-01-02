"""Use in-memory assets for study images, persistent assets for real edits."""
import contextvars
from contextlib import contextmanager
import hashlib

import numpy as np

from . import media

_pool=contextvars.ContextVar('portrait_study_assets',default=None)


@contextmanager
def transient(assets):
    token=_pool.set(assets)
    try:yield
    finally:_pool.reset(token)


def put(a):
    store=_pool.get()
    if store is None:return media.put(a)
    a=np.ascontiguousarray(a)
    h=hashlib.sha256(str((a.shape,a.dtype.str)).encode())
    h.update(memoryview(a).cast('B'))
    store[h.hexdigest()]=a
    return h.hexdigest()


def array(key):
    store=_pool.get()
    return media.array(key) if store is None else store[key]
