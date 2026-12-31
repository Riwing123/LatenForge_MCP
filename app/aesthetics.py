"""Studio-wide visual preferences. Addresses are index entries, never server-side reads."""
import json
import re
from pathlib import PureWindowsPath, PurePosixPath
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator

from .media import TYPES
from .state import Base, Conflict, db, dump

IMAGE_TYPES = TYPES | {'.gif', '.avif', '.heic', '.heif', '.bmp', '.jxl', '.psd'}


def address_key(address):
    if re.search(r'[\x00-\x1f\x7f]', address):
        raise ValueError('例图地址不能包含控制字符')
    if re.match(r'^https?://', address, re.I):
        url = urlsplit(address)
        if (not url.hostname or url.username is not None or '\\' in address
                or any(c.isspace() for c in address) or url.port == 0):
            raise ValueError('请填写不含登录信息的 HTTP 或 HTTPS 地址')
        # Preserve case-sensitive paths and query parameters.
        return url._replace(netloc=url.netloc.lower()).geturl()
    if re.match(r'^[a-zA-Z]:[\\/]', address):
        path = PureWindowsPath(address)
    elif address.startswith('/') and not address.startswith('//'):
        path = PurePosixPath(address)
    else:
        raise ValueError('请填写本地图片的绝对路径或 HTTP(S) 地址')
    if path.suffix.lower() not in IMAGE_TYPES:
        raise ValueError('请填写图片文件路径')
    return path


class Reference(Base):
    id: int | None = Field(None, strict=True, ge=1)
    address: str = Field(min_length=1, max_length=2048, strict=True)
    note: str = Field('', max_length=160, strict=True)

    @field_validator('address')
    @classmethod
    def clean_address(cls, value):
        value = value.strip()
        if value.startswith('"') and value.endswith('"'):
            value = value[1:-1].strip()
        return value

    @field_validator('note')
    @classmethod
    def clean_note(cls, value):
        if '\0' in value:
            raise ValueError('例图说明不能含空字符')
        return value.strip()


class Update(Base):
    revision: int = Field(ge=0, strict=True)
    text: str | None = Field(None, max_length=4000, strict=True)
    references: list[Reference] | None = Field(None, max_length=50)

    @field_validator('text')
    @classmethod
    def clean_text(cls, value):
        if value is None:
            return None
        if '\0' in value:
            raise ValueError('审美偏好不能含空字符')
        return value.replace('\r\n', '\n').replace('\r', '\n') if value.strip() else ''

    @model_validator(mode='after')
    def check_index(self):
        if self.text is None and self.references is None:
            raise ValueError('请提供审美偏好或例图索引')
        seen = set()
        for item in self.references or []:
            key = address_key(item.address)
            if key in seen:
                raise ValueError('例图地址重复')
            seen.add(key)
        return self


def load(c):
    row = c.execute('SELECT revision,body,refs FROM aesthetic_preferences WHERE id=1').fetchone()
    if not row:
        return dict(revision=0, text='', references=[])
    return dict(revision=row['revision'], text=row['body'], references=json.loads(row['refs']))


def read():
    with db() as c:
        return load(c)


def save(update):
    with db(True) as c:
        current = load(c)
        if update.revision != current['revision']:
            raise Conflict('审美偏好已更新，请载入新版本')
        row = c.execute('SELECT next_id FROM aesthetic_preferences WHERE id=1').fetchone()
        next_id = row['next_id'] if row else 1
        if update.references is not None:
            existing = {ref['id'] for ref in current['references']}
            refs = []
            for ref in update.references:
                if ref.id is None:
                    number = next_id
                    next_id += 1
                else:
                    if ref.id not in existing:
                        raise ValueError('例图编号无效或重复')
                    existing.remove(ref.id)
                    number = ref.id
                refs.append(dict(id=number, address=ref.address, note=ref.note))
            current['references'] = refs
        if update.text is not None:
            current['text'] = update.text
        current['revision'] += 1
        # A removed number must never silently point at a different photo.
        c.execute('INSERT OR REPLACE INTO aesthetic_preferences(id,revision,body,refs,next_id) VALUES(1,?,?,?,?)',
                  (current['revision'], current['text'], dump(current['references']), next_id))
        return current
