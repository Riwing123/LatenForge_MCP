"""One Markdown workflow per studio, with optional visual preferences."""
from pydantic import Field, field_validator
from . import aesthetics
from .local_tools import inventory
from .media import ROOT
from .state import Base, Conflict, db

WORKFLOW = (ROOT / 'WORKFLOW.md').read_text(encoding='utf-8').strip()
PROTOCOL = (ROOT / 'AGENTS.md').read_text(encoding='utf-8').strip()
TOOL_POLICY = PROTOCOL.split('## 工具调用边界', 1)[1].split('\n## ', 1)[0].strip()

class Settings(Base):
    revision: int = Field(ge=0, strict=True)
    instructions: str = Field(min_length=1, max_length=12000, strict=True)

    @field_validator('instructions')
    @classmethod
    def check_text(cls, text):
        if not text.strip() or '\0' in text:
            raise ValueError('工作指令不能为空或包含空字符')
        return text.replace('\r\n', '\n').replace('\r', '\n')

def load(c):
    row = c.execute('SELECT revision, body FROM project_instructions WHERE id=1').fetchone()
    return Settings(revision=row['revision'] if row else 0,
                    instructions=(row and row['body']) or WORKFLOW)

def guidance(settings):
    # No second default prompt, private draft, repository URLs or runtime plumbing.
    fields = ('purpose', 'when', 'input', 'output', 'avoid', 'fallback', 'call')
    tools = {t['name']: {k:t[k] for k in fields} for t in inventory(direct_only=True)
             if t['status'] != 'missing'}
    return dict(toolPolicy=TOOL_POLICY, tools=tools, instructions=settings.instructions)

def snapshot(c):
    result = guidance(load(c))
    prefs = aesthetics.load(c)
    if prefs['text'] or prefs['references']:
        result['aesthetics'] = prefs
    return result

def current():
    with db() as c:
        return snapshot(c)

def inspect_settings():
    with db() as c:
        settings = load(c)
        prefs = aesthetics.load(c)
    return dict(settings=settings, aesthetics=prefs, original=WORKFLOW, protocol=PROTOCOL, toolPolicy=TOOL_POLICY, tools=inventory())

def save(settings):
    with db(True) as c:
        if load(c).revision != settings.revision:
            raise Conflict('其他窗口已更新工作指令，请载入新版本')
        saved = settings.model_copy(update=dict(revision=settings.revision+1))
        # NULL follows the bundled Markdown after a reset, including future updates.
        body = None if saved.instructions == WORKFLOW else saved.instructions
        c.execute('INSERT OR REPLACE INTO project_instructions(id,revision,body) VALUES(1,?,?)',
                  (saved.revision, body))
    return dict(settings=saved)
