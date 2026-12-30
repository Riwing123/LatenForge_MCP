"""Native RGB cube tables and the project-local catalog of imported LUTs."""
import os
import re
import uuid
from pathlib import Path
import numpy as np
from functools import lru_cache
from .media import PROJECT, put, safe_id
from .state import db

LUTS=PROJECT/'luts'

def read_cube(raw):
    if len(raw)>20*1024*1024:raise ValueError('LUT 超过 20 MiB')
    rows=[]
    size=0
    for line in raw.decode('utf-8-sig').splitlines():
        parts=line.partition('#')[0].strip().split()
        if not parts or parts[0]=='TITLE':continue
        if parts[0]=='LUT_3D_SIZE':
            if size or len(parts)!=2:raise ValueError('无效的立方体尺寸声明')
            size=int(parts[1])
            if not 2<=size<=65:raise ValueError('仅支持 2 到 65 阶 3D LUT')
        elif parts[0] in ('DOMAIN_MIN','DOMAIN_MAX'):
            if list(map(float,parts[1:]))!=[float(parts[0]=='DOMAIN_MAX')]*3:raise ValueError('仅支持标准 0~1 输入域')
        else:
            if not size or len(parts)!=3 or len(rows)>=size**3:raise ValueError('仅支持标准 .cube 3D LUT')
            vals=[float(p) for p in parts]
            if not all(abs(v)<1e4 for v in vals):raise ValueError('LUT 数值异常')
            rows.append(vals)
    if not size or len(rows)!=size**3:raise ValueError('LUT 行数和阶数不匹配')
    return put(np.array(rows,'float32').reshape((size,size,size,3)))

def lut_directory():
    LUTS.mkdir(exist_ok=True)
    if LUTS.resolve()!=LUTS:raise ValueError('LUT 目录不可用')
    return LUTS

def lut_catalog():
    folder=lut_directory()
    with db() as c:
        rows=c.execute('SELECT asset,name,filename FROM lut_library WHERE hidden=0 ORDER BY name COLLATE NOCASE,asset')
        return {'folder':str(folder),'canOpen':hasattr(os,'startfile'),'items':[dict(r) for r in rows]}

def open_lut_directory():
    if not hasattr(os,'startfile'):raise ValueError('请复制 LUT 目录路径')
    # Only the fixed project folder can be opened, never a client-supplied path.
    os.startfile(str(lut_directory()),'explore')
    return {'ok':True}

def import_cube(filename,raw):
    path=Path(filename.replace('\\','/'))
    if path.suffix.lower()!='.cube':raise ValueError('请选择 .cube 文件')
    asset=read_cube(raw)
    folder=lut_directory()
    stem=re.sub(r'[\x00-\x1f<>:"/\\|?*]', '_',path.stem).strip()[:96] or 'LUT'
    # The decoded grid identifies equivalent files even if their titles differ.
    # Documents keep independent look snapshots referencing the immutable grid.
    with db(True) as c:
        old=c.execute('SELECT name,filename,hidden FROM lut_library WHERE asset=?',(asset,)).fetchone()
        if old and not old['hidden']:name=old['name']
        else:
            name=stem
            n=1
            while c.execute('SELECT 1 FROM lut_library WHERE name=? COLLATE NOCASE AND hidden=0',(name,)).fetchone():
                n+=1
                suffix=f' ({n})'
                name=stem[:96-len(suffix)]+suffix
        stored=old['filename'] if old else None
        if not stored or not (folder/stored).is_file():
            # A display name may contain separators, so never use it as a path.
            stored=f'{uuid.uuid4().hex[:12]}-{stem[:48]}.cube'
            with (folder/stored).open('xb') as f:f.write(raw)
        c.execute('''INSERT INTO lut_library(asset,name,filename) VALUES(?,?,?)
                     ON CONFLICT(asset) DO UPDATE SET name=excluded.name,filename=excluded.filename,hidden=0''',
                  (asset,name,stored))
    return dict(asset=asset,name=name,strength=1,afterCustom=True)

def manage_lut(asset,name):
    """A removal hides only the catalog entry. Never unlink files or rewrite history."""
    safe_id(asset)
    with db(True) as c:
        if name is None:
            updated=c.execute('UPDATE lut_library SET hidden=1 WHERE asset=? AND hidden=0',(asset,))
        else:
            name=name.strip()
            if not 1<=len(name)<=96 or not name.isprintable():raise ValueError('请输入 1 到 96 个字符的 LUT 名称')
            if c.execute('SELECT 1 FROM lut_library WHERE name=? COLLATE NOCASE AND asset<>? AND hidden=0',(name,asset)).fetchone():
                raise ValueError('LUT 名称已存在')
            updated=c.execute('UPDATE lut_library SET name=? WHERE asset=? AND hidden=0',(name,asset))
        if not updated.rowcount:raise ValueError('LUT 已移出库')
    return lut_catalog()

@lru_cache(4)
def film(kind):
    b,g,r=np.mgrid[0:1:33j,0:1:33j,0:1:33j]
    raw=np.stack((r,g,b),axis=-1)
    y=raw@np.array([.2126,.7152,.0722])
    l=y[...,None]
    if kind=='negative':
        rgb=l+(raw-l)*.9+(.5-l)*(.10+.07*(2*l-1)**2)
        rgb+=np.array([.024,-.004,-.021])*l+np.array([-.019,.003,.033])*(1-l)
    elif kind=='chrome':
        rgb=l+(raw-l)*1.14+.60*(l-.5)*l*(1-l)
        rgb+=np.array([-.028,.006,.025])*(1-l)+np.array([.009,0,-.012])*l
    elif kind=='silver':
        l=(raw@np.array([.32,.58,.10]))[...,None]
        rgb=(.018+.973*l+.87*(l-.5)*l*(1-l))*np.ones(3)
    else:raise ValueError('未知胶片风格')
    return put(rgb.astype('float32'))
