"""One photo and one reviewed algorithm per interpreter. -I is not a sandbox."""
import hashlib
import json
import os
import sys
from contextlib import closing
from multiprocessing.shared_memory import SharedMemory
from pathlib import Path
from types import ModuleType

import numpy as np


def load(script):
    # Execute exactly the bytes checked here, even if the file changes while
    # starting the process. Keep imports and per-algorithm lookup tables warm.
    code = script.read_bytes()
    if hashlib.sha256(code).hexdigest() != script.stem:
        raise ValueError('算法版本缺失或有变化')
    # Preserve runpy's script name and module lookup for decorators and types.
    module = ModuleType('<run_path>')
    module.__file__, module.__package__ = str(script), ''
    sys.modules[module.__name__] = module
    exec(compile(code, str(script), 'exec'), module.__dict__)
    fn = getattr(module, 'render', None)
    if not callable(fn):
        raise ValueError('扩展必须提供 render(image, params)')
    return fn


def run(fn, request):
    with closing(SharedMemory(name=request['memory'])) as shm:
        frame = np.ndarray(tuple(request['shape']), dtype=np.uint16, buffer=shm.buf)
        # A plugin may modify or retain its input. Give it owned memory that
        # cannot alias a future frame or outlive the underlying mapping.
        out = fn(frame.copy(), request['params'])
        if not isinstance(out, np.ndarray) or out.dtype != np.uint16 or out.shape != frame.shape:
            raise ValueError('扩展必须返回等尺寸 RGB16')
        frame[:] = out


def main():
    # Keep stdout (including prints from third-party native libraries) out
    # of the protocol and prevent input() from consuming the next request.
    reader = os.fdopen(os.dup(0), 'rb')
    writer = os.fdopen(os.dup(1), 'wb')
    with open(os.devnull, 'r+b') as null:
        os.dup2(null.fileno(), 0)
        os.dup2(null.fileno(), 1)
    script = Path(sys.argv[1])
    with reader, writer:
        fn = None
        for line in reader:
            try:
                if fn is None:
                    fn = load(script)
                run(fn, json.loads(line))
            except BaseException as error:
                reason = f'{type(error).__name__}: {error}'[:350]
                writer.write(json.dumps(dict(error=reason)).encode('ascii') + b'\n')
                writer.flush()
                return
            writer.write(b'{"ok":true}\n')
            writer.flush()


if __name__ == '__main__':
    main()
