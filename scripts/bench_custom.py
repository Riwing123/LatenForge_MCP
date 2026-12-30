"""Measure custom operations on synthetic RGB16 previews in a disposable project."""
import hashlib
import os
from pathlib import Path
import statistics
import tempfile
from time import perf_counter

import numpy as np


def run(folder):
    # Override paths before importing the engine. Never register a test script
    # in the studio's trust directory or read its documents.
    os.environ['PHOTOCORE_PROJECT'] = str(folder)
    from app import custom
    from app.pixels import execute_custom
    from examples.curve import render as curve

    custom.TRUSTED = folder / 'trusted'
    custom.TRUSTED.mkdir()
    operations = folder / 'operations'
    operations.mkdir()
    examples = [
        ('identity', b'def render(image, params): return image'),
        ('curve', (custom.ROOT / 'examples/curve.py').read_bytes()),
    ]
    rng = np.random.default_rng(42)
    for label, code in examples:
        digest = hashlib.sha256(code).hexdigest()
        (operations / (digest + '.py')).write_bytes(code)
        (custom.TRUSTED / digest).touch()
        for h, w in [(768, 1152), (1200, 1800)]:
            img = rng.integers(0, 65536, (h, w, 3), dtype=np.uint16)
            custom.pool.close()
            times = []
            for i in range(10):
                params = dict(pivot=.4, lift=i + 3)
                op = dict(hash=digest, params=params)
                start = perf_counter()
                out = execute_custom(img, op, 'synthetic')
                times.append((perf_counter() - start) * 1000)
                expected = curve(img, params) if label == 'curve' else img
                assert np.array_equal(out, expected)
            print(f'{label:8} {w}x{h} cold {times[0]:.2f} ms, '
                  f'warm median {statistics.median(times[1:]):.2f} ms')
    print(custom.pool.status())
    custom.pool.close()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / '.runtime') as tmp:
        run(Path(tmp))
