"""Deliver a single edit ticket to the Codex conversation that owns the panel."""
import logging
import os
import re
import subprocess
import uuid

from .designer import codex
from .media import ROOT

log=logging.getLogger('uvicorn.error')


def instruction(key,port):
    # Only a validated ticket goes into the message. The photo, prompt and
    # selection remain in the authenticated studio until Codex claims it.
    if not re.fullmatch(r'[a-zA-Z0-9-]{8,64}',key):raise ValueError('Invalid ticket')
    port=int(port)
    if not 1<=port<=65535:raise ValueError('Invalid studio port')
    # A resumed Desktop thread does not inherit the queue process environment.
    suffix='' if port==7926 else f'（端口 {port}）'
    return f'$latent-forge 领取并执行修图 #{key}{suffix}'


def deliver(key,thread,port):
    """Use the existing thread only. Never start a new chat or a local preset."""
    target=str(uuid.UUID(thread))
    message=instruction(key,port)
    exe=codex()
    # A shared studio may have been started by a completely different chat.
    env={k:v for k,v in os.environ.items() if k.upper() not in
         ('CODEX_THREAD_ID','CODEX_SESSION_ID','PHOTOCORE_CODEX_THREAD','PHOTOCORE_AUTO_UI')}
    env['PHOTOCORE_PORT']=str(port)
    # Desktop can own the thread even with no shared daemon. Queue through
    # the CLI's embedded server in that case. Never compete for the writer
    # with exec resume, and never send twice after an ambiguous response.
    try:
        result=subprocess.run([exe,'queue','--thread',target,'--message',message,'--resume'],
            cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,timeout=30,encoding='utf-8',errors='replace',
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except subprocess.TimeoutExpired:
        log.warning('Codex queue acknowledgement timed out for %s. Waiting for claim.',key)
        return 'unknown'
    if result.returncode:
        # Never log the command, thread, prompt or raw CLI output.
        log.warning('Codex queue rejected %s (exit %s)',key,result.returncode)
        return 'failed'
    # --resume is best effort *after* durable enqueue. Warnings about the
    # daemon do not invalidate the message. Only bridge.claim marks it running.
    log.info('Codex queued %s, awaiting claim',key)
    return 'queued'
