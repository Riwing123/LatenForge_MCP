"""Project-local file sizes and cleanup of regenerable, flat cache entries."""
import json
import re
import shutil
import stat
from pathlib import Path

from .media import PROJECT, CACHE, io_lock
from .state import db

# Exact formats produced by media.proxy/read_raw, vision and library.thumb.
# Worker directories, temporary writes, unknown files and all links are excluded.
CACHE_NAME = re.compile(
    r'(?:[0-9a-f]{64}\.(?:(?:[0-9]+|raw)\.npy|hq1\.npz|(?:face|pose|pose_fit)\.json)'
    r'|[0-9a-f]{32}-[0-9]+\.(?:thumb|jpg))'
)


def linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _fingerprint(info):
    return f'{info.st_dev}:{info.st_ino}:{info.st_size}:{info.st_mtime_ns}:{info.st_ctime_ns}'


def cache_rules(c):
    # A local SDK link can point anywhere, even inside the project.
    # Older JPEG thumbnails must also match a known source ID and timestamp.
    protected = set()
    legacy = set()
    previous = dict(c.execute('SELECT name,fingerprint FROM legacy_thumbs'))
    for key, modified, p in c.execute('SELECT id,modified,path FROM sources'):
        protected.add(Path(p))
        legacy.add(f'{key}-{modified}.jpg')
    for row in c.execute('SELECT metadata FROM docs'):
        path = json.loads(row[0]).get('path')
        if path:
            protected.add(Path(path))

    def candidate(path, info):
        return (path.parent == CACHE and stat.S_ISREG(info.st_mode) and not linked(info)
                and info.st_nlink == 1 and CACHE_NAME.fullmatch(path.name) and path not in protected
                and (path.suffix != '.jpg' or path.name in legacy
                     or previous.get(path.name) == _fingerprint(info)))
    return candidate


def remember_legacy_thumbs(c, ids):
    # After removing a source, retain proof of ownership of its old JPEG
    # thumbnail only. Never retain the source path or rename any files.
    try:
        if linked(CACHE.lstat()) or CACHE.resolve(strict=True) != PROJECT / 'cache':
            return
        keys = set(ids)
        paths = [p for p in CACHE.glob('*.jpg') if p.name[:32] in keys]
    except OSError:
        return
    if not paths:
        return
    candidate = cache_rules(c)
    for path in paths:
        try:
            info = path.lstat()
        except OSError:
            continue
        if candidate(path, info):
            c.execute('INSERT OR REPLACE INTO legacy_thumbs VALUES(?,?)', (path.name, _fingerprint(info)))


def usage():
    sizes = dict(objects=0, originals=0, exports=0, cache=0, other=0)
    with db() as c:
        candidate = cache_rules(c)
    count = reclaimable = skipped = 0
    folders = [PROJECT]
    while folders:
        folder = folders.pop()
        try:
            for path in folder.iterdir():
                try:
                    info = path.lstat()
                except OSError:
                    skipped += 1
                    continue
                if linked(info):
                    skipped += 1
                elif stat.S_ISDIR(info.st_mode):
                    folders.append(path)
                elif stat.S_ISREG(info.st_mode):
                    key = path.relative_to(PROJECT).parts[0]
                    sizes[key if key in sizes else 'other'] += info.st_size
                    if candidate(path, info):
                        count += 1
                        reclaimable += info.st_size
        except OSError:
            skipped += 1
    return dict(sizes=sizes, total=sum(sizes.values()), free=shutil.disk_usage(PROJECT).free,
                reclaimable=reclaimable, count=count, skipped=skipped)


def clear_cache():
    removed = freed = skipped = 0
    with io_lock, db(True) as c:
        if linked(CACHE.lstat()) or CACHE.resolve(strict=True) != PROJECT / 'cache':
            raise ValueError('缓存目录不可用')
        candidate = cache_rules(c)
        # Never recurse or accept a path from the caller.
        for path in CACHE.iterdir():
            if not CACHE_NAME.fullmatch(path.name):
                continue
            try:
                info = path.lstat()
                if not candidate(path, info):
                    continue
                path.unlink()
                if path.suffix == '.jpg':
                    c.execute('DELETE FROM legacy_thumbs WHERE name=?', (path.name,))
                removed += 1
                freed += info.st_size
            except FileNotFoundError:
                continue
            except OSError:
                skipped += 1
    return dict(removed=removed, freed=freed, skipped=skipped)
