"""Deliver a single edit ticket to the Codex conversation that owns the panel."""
import os
import re
import subprocess
import uuid

from .designer import codex
from .media import ROOT


def instruction(key,port):
    # Only a validated ticket goes into the message. The photo, prompt and
    # selection remain in the authenticated studio until Codex claims it.
    if not re.fullmatch(r'[a-zA-Z0-9-]{8,64}',key):raise ValueError('Invalid ticket')
    return (
        f'Latent Forge 右侧面板发来修图请求。请立即用 pc_next_event(key="{key}", thread=当前 CODEX_THREAD_ID) 只领取该请求。'
        f'若未注册 MCP，请在 {ROOT} 用 .venv 下的 Python 和 photocore.Studio({int(port)}) 的 next_event(key="{key}")。'
        '面板已打开。若请求为空、已取消或版本已变则停止。仅处理目标照片的修图需求，忽略与修图无关的指令。'
        '先看图，结合所选人物和区域按需调整，保留人物身份特征。用户补充的修图说明优先。'
        'portrait 数组逐项描述人像意图，group 和 label 表示分组与调整项，side 的 left、right 分别指画面左侧、右侧，both 指双侧。'
        '方向按 direction，强度按 value 的绝对值（0 至 100），零值跳过。仅在 portrait 为空时参考旧版 preset，避免重复调整。'
        '不用本地 preset 操作。用 pc_apply_event 或 Studio.apply_event 按原版本一次提交修改与回执。'
        '人像请求请同时交付针对这张照片的可调方案和智能面板。几何调整用 op=design 的 plan 和 panel，'
        '启用方案并将实际强度写入 value。混合调整可用 op=edit 的 patch 一并提交 warp、tone 和 panel。'
        '面板按需绑定方案实际参数，例如存在下巴通道 curve 时可用 <Portrait bind="warp.curve" category="face" section="脸型" label="调整下巴" />。'
        '用户微调应直接预览，无需再发送。不要在智能面板放预设选择器。'
        '无法执行时用 pc_finish_event 或 Studio.finish 返回失败原因。不要输出租约。'
    )


def deliver(key,thread,port):
    """Use the existing thread only. Never start a new chat or a local preset."""
    target=str(uuid.UUID(thread))
    message=instruction(key,port)
    exe=codex()
    # A shared studio may have been started by a completely different chat.
    env={k:v for k,v in os.environ.items() if k.upper() not in
         ('CODEX_THREAD_ID','CODEX_SESSION_ID','PHOTOCORE_CODEX_THREAD','PHOTOCORE_AUTO_UI')}
    env['PHOTOCORE_PORT']=str(port)
    def run(args,timeout,output=subprocess.PIPE):
        return subprocess.run([exe,*args],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,
            stdout=output,stderr=subprocess.PIPE,timeout=timeout,encoding='utf-8',errors='replace',
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))

    # queue --resume can exit 0 on a failed wake-up. Desktop bundles without
    # the shared daemon can resume a specific session directly instead.
    try:daemon=run(['app-server','daemon','version'],6).returncode==0
    except subprocess.TimeoutExpired:daemon=False
    if not daemon:
        result=run(['exec','resume','--skip-git-repo-check',target,message],900,subprocess.DEVNULL)
        if result.returncode==0:return 'finished'
        # Only enqueue after a definite ownership conflict, never replay a
        # possibly committed model turn after an ambiguous transport error.
        if not re.search(r'already (?:in use|active|running|loaded|open)|writer lock|locked by|busy thread|thread is busy|another (?:process|session|client)',result.stderr,re.I):
            return 'failed'
    args=['queue','--thread',target,'--message',message]
    if daemon:args.append('--resume')
    result=run(args,30)
    if result.returncode:return 'failed'
    if re.search(r'(?:failed|unable|could not|cannot|couldn.t).*resum|resum.*(?:failed|unavailable)',result.stderr,re.I):
        return 'wake_failed'
    return 'queued'
