"""A file catalog, separate from editable documents. Index names only, by explicit local request."""
import os,hashlib,io
from pathlib import Path
from PIL import Image,ImageOps
from .media import PROJECT,CACHE,RAW,TYPES,import_master,read_raw,io_lock
from .state import db,get,add,filmstrip,Conflict
from .storage import remember_legacy_thumbs

with db(True) as c:
    c.executescript("""
    CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY, path TEXT UNIQUE, folder TEXT, name TEXT,
                                     ext TEXT, bytes INTEGER, modified INTEGER);
    CREATE INDEX IF NOT EXISTS by_folder ON sources(folder,name);
    CREATE TABLE IF NOT EXISTS legacy_thumbs(name TEXT PRIMARY KEY, fingerprint TEXT NOT NULL);
    """)
def scan(folder,recursive=False):
    root=Path(folder).resolve(strict=True)
    if not root.is_dir() or root.is_relative_to(PROJECT) or str(root).startswith('\\\\'):
        raise ValueError('需指定本地照片目录')
    skipped=[]
    results=[]
    def error(e):skipped.append(e.errno)
    for current,dirs,files in os.walk(root,onerror=error):
        dirs[:]=[k for k in dirs if recursive and k.lower() not in
                 {'$recycle.bin','system volume information','.git','.venv','node_modules','photocore','windows','windows.old','program files','program files (x86)','programdata'}
                 and not k.lower().endswith('.pcore') and not (Path(current)/k).is_junction() and not (Path(current)/k).is_symlink()]
        for name in files:
            p=Path(current)/name
            suffix=p.suffix.lower()
            if suffix not in TYPES or p.is_symlink(): continue
            try:stat=p.stat()
            except OSError as e:error(e);continue
            if stat.st_size<4096:continue
            key=hashlib.sha256(os.path.normcase(str(p)).encode('utf8')).hexdigest()[:32]
            results.append((key,str(p),str(p.parent),name,suffix[1:],stat.st_size,stat.st_mtime_ns))
    with db(True) as c:
        if not skipped:
            folders=[r[0] for r in c.execute('SELECT DISTINCT folder FROM sources')
                     if Path(r[0])==root or (recursive and Path(r[0]).is_relative_to(root))]
            c.executemany('DELETE FROM sources WHERE folder=?',[(k,) for k in folders])
        c.executemany('INSERT OR REPLACE INTO sources VALUES(?,?,?,?,?,?,?)',results)
    return dict(count=len(results),failed=len(skipped),folder=str(root))
def listing(q='',folder='',offset=0,limit=48):
    size=min(max(1,int(limit)),96)
    where="WHERE instr(lower(name),lower(?))>0 AND (?='' OR folder=?)"
    args=(q,folder,folder)
    with db() as c:
        total=c.execute('SELECT COUNT(*) FROM sources '+where,args).fetchone()[0]
        folders=[dict(r) for r in c.execute('SELECT folder,count(*) count FROM sources GROUP BY folder ORDER BY folder')]
        items=[dict(r) for r in c.execute('SELECT id,name,ext,folder,bytes,modified FROM sources '+where+
                ' ORDER BY modified DESC,id LIMIT ? OFFSET ?',(*args,size,max(0,offset)))]
        return dict(items=items,total=total,folders=folders)
def remove(ids):
    """Forget only index entries. Never resolve or unlink their paths."""
    with io_lock, db(True) as c:
        remember_legacy_thumbs(c,ids)
        return c.executemany('DELETE FROM sources WHERE id=?',[(key,) for key in ids]).rowcount

def locate(key):
    with db() as c:r=c.execute('SELECT * FROM sources WHERE id=?',(key,)).fetchone()
    if not r:raise ValueError('图库项目不存在')
    p=Path(r['path'])
    st=p.stat()
    if p.resolve()!=p or st.st_size!=r['bytes'] or st.st_mtime_ns!=r['modified']:
        raise Conflict('文件已变化，请重新索引目录')
    return p
def thumb(key):
    p=locate(key)
    # Use a cache-only suffix so orphan thumbnails can be purged without
    # classifying unregistered photographs as disposable.
    dst=CACHE/(key+'-'+str(p.stat().st_mtime_ns)+'.thumb')
    with io_lock:
        if dst.exists():return dst.read_bytes()
        legacy=dst.with_suffix('.jpg')
        if legacy.exists():return legacy.read_bytes()
    src=io.BytesIO(read_raw(p,'thumbnail')) if p.suffix.lower() in RAW else p
    with Image.open(src) as im:
        im.draft('RGB',(320,320));im.thumbnail((320,320))
        out=io.BytesIO()
        ImageOps.exif_transpose(im).convert('RGB').save(out,'JPEG',quality=85)
        preview=out.getvalue()
    import uuid
    tmp=dst.with_suffix('.'+uuid.uuid4().hex+'.tmp')
    tmp.write_bytes(preview);tmp.replace(dst)
    return preview
def select(key):
    src=locate(key)
    from .media import filehash
    digest=filehash(src)[:20]
    with db() as c:linked=c.execute('SELECT id FROM docs WHERE id=?',(digest,)).fetchone()
    if linked:
        filmstrip([digest],True)
        return get(digest)
    return get(add(import_master(src)))
