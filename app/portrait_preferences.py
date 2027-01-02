"""Read existing per-direction settings for new edits and agent guidance."""
from collections import defaultdict
import json
from statistics import median

from .portrait_atlas import LIFT_AXES, DETAIL_AXES
from .state import db


def read(c):
    row=c.execute('SELECT revision,body FROM portrait_taste WHERE id=1').fetchone()
    return dict(revision=row[0],votes=json.loads(row[1])) if row else dict(revision=0,votes=[])


def aggregate(votes):
    groups=defaultdict(list)
    for row in votes:groups[(row['uid'],row['level']<0)].append(row)
    return {key:tuple(median(row[k] for row in rows)/100 for k in ('amount','detail'))
            for key,rows in groups.items()}


def gains():
    with db() as c:return aggregate(read(c)['votes'])


def guide(c):
    state=read(c)
    if not state['votes']:return None
    items=[dict(id=uid,direction='negative' if neg else 'positive',strength=x,secondary=y,
                secondaryType='lift' if uid in LIFT_AXES else 'detail' if uid in DETAIL_AXES else None)
           for (uid,neg),(x,y) in aggregate(state['votes']).items()]
    return dict(revision=state['revision'],preferences=items,
                policy='用户在本地样片上选定的相对力度和辅助效果，只作审美参考。照片现状、明确文字及保护要求优先。已应用的参数勿重复叠加。')
