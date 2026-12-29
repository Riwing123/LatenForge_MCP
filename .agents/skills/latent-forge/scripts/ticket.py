"""SDK fallback for a single panel notification. Keep credentials out of chat."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import uuid

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from photocore import Studio


def run(args):
    thread = str(uuid.UUID(os.environ['CODEX_THREAD_ID']))
    if not re.fullmatch(r'[a-zA-Z0-9-]{8,64}', args.key) or not 1 <= args.port <= 65535:
        raise ValueError('Invalid notification')
    # Notifications must refer to the running studio. Never spawn another one.
    os.environ['PHOTOCORE_AUTOSTART'] = '0'
    studio = Studio(args.port, thread=thread)
    folder = ROOT / '.runtime' / 'panel-tickets' / thread / str(args.port)
    ticket = folder / (args.key + '.json')
    preview = folder / (args.key + '.jpg')
    if args.action == 'claim':
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        event = studio.next_event(kind='edit', key=args.key)
        if not event:
            return None
        created = False
        try:
            private = {k: event[k] for k in ('id', 'lease', 'doc', 'rev')}
            with ticket.open('x', encoding='utf8') as f:
                created = True
                json.dump(private, f)
            preview.write_bytes(studio.view(event['doc'], head=event['head'], edge=1280, format='jpg'))
        except Exception:
            if created:
                ticket.unlink(missing_ok=True)
                preview.unlink(missing_ok=True)
            studio.finish(event, '无法准备原版本预览', status='failed')
            raise
        return dict({k: v for k, v in event.items() if k != 'lease'}, preview=str(preview), root=str(ROOT))

    event = json.loads(ticket.read_text(encoding='utf8'))
    if event['id'] != args.key:
        raise ValueError('Ticket mismatch')
    if args.action == 'apply':
        data = sys.stdin.buffer.read() if args.operation == '-' else Path(args.operation).read_bytes()
        operation = json.loads(data)
        result = studio.apply_event(event, operation, args.receipt)
        result = dict(status='done', rev=result['rev'], head=result['head'])
    else:
        status = 'renew' if args.action == 'renew' else 'failed'
        result = studio.finish(event, args.receipt, status=status)
        result = dict(status=result['status'])
    if args.action != 'renew':
        ticket.unlink(missing_ok=True)
        preview.unlink(missing_ok=True)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['claim', 'apply', 'renew', 'fail'])
    parser.add_argument('key')
    parser.add_argument('--port', type=int, default=7926)
    parser.add_argument('--operation')
    parser.add_argument('--receipt', default='')
    args = parser.parse_args()
    if args.action == 'apply' and not args.operation:
        parser.error('apply requires --operation')
    print(json.dumps(run(args), ensure_ascii=False))
