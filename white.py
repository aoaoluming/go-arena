"""DSH Web 0.2.2-rc.5. Reuse only the local, explicitly trusted Liangshen preset."""
import asyncio
from contextlib import closing
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import uuid
from urllib.parse import urlencode

HOME = Path.home()
BASE = 'http://127.0.0.1:13080' if os.name=='nt' else 'http://127.0.0.1:3080'
PRESET = HOME / '.dsh/.agent-presets/liangshen/agent.cordis.yml'


def _owned_by_user(path):
    # Windows pathlib has no owner(). Compare SIDs, independent of name format.
    ps = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    check = ("$ErrorActionPreference='Stop'; "
             "$acl=[IO.File]::GetAccessControl($env:DSH_OWNER_CHECK); "
             "if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value "
             "-ne [Security.Principal.WindowsIdentity]::GetCurrent().User.Value) { exit 1 }")
    return subprocess.run([ps, '-NoProfile', '-NonInteractive', '-Command', check],
                          env=dict(os.environ, DSH_OWNER_CHECK=str(path)), timeout=10,
                          creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0


def _login():
    # Never forward launch tokens or cookies to a caller-supplied address or proxy.
    if os.name=='nt':
        import psutil
        listeners=[c for c in psutil.net_connections(kind='tcp4') if c.status=='LISTEN' and c.laddr==('127.0.0.1',13080)]
        if len(listeners)!=1 or not listeners[0].pid:
            raise RuntimeError('Local DSH Web is not listening on 127.0.0.1:13080')
        proc=psutil.Process(listeners[0].pid)
        args=proc.cmdline()
        path=HOME/'.dsh/web-launch-token'
        if (proc.username()!=psutil.Process().username() or 'web' not in args
                or not any('dsh' in a.lower() for a in args)
                or not path.is_file() or path.is_symlink() or not _owned_by_user(path)):
            raise RuntimeError('Cannot verify local DSH Web process or token owner')
    else:
        pid = int((HOME / 'free/work/dsh/dsh-web.pid').read_text())
        proc = Path('/proc') / str(pid)
        args = (proc / 'cmdline').read_bytes().split(b'\0')
        listeners = subprocess.check_output(['/usr/bin/ss', '-H', '-ltnp', 'sport = :3080'], text=True)
        if not (proc.stat().st_uid == os.getuid() and b'web' in args and any(b'dsh' in a for a in args)
                and any(BASE[7:] in line.split() and f'pid={pid},' in line for line in listeners.splitlines())):
            raise RuntimeError('Cannot verify DSH Web process')
        path = HOME / '.dsh/web-launch-token'
        if path.stat().st_mode & 0o077 or path.stat().st_uid != os.getuid():
            raise RuntimeError('DSH Web token must be private')
    with closing(http.client.HTTPConnection(BASE[7:], timeout=10)) as conn:
        conn.request('GET', '/?' + urlencode({'token': path.read_text().strip()}))
        response = conn.getresponse()
        cookie = response.getheader('Set-Cookie', '').split(';')[0]
        if response.status != 303 or not cookie.startswith('dsh-auth-'):
            raise RuntimeError('DSH Web authentication failed')
        return cookie


def _rpc(cookie, method, request):
    namespace='agentPresets/' if method=='roster' else 'session/'
    if method=='roster':
        method='list'
    headers = {'Content-Type': 'application/json', 'Origin': BASE, 'Referer': BASE+'/', 'Cookie': cookie}
    payload = {'type': 'client-request', 'rpcId': str(uuid.uuid4()), 'method': namespace+method,
               'payload': {'args': {} if request is None else {('_request' if method=='list' else 'request'): request}}}
    with closing(http.client.HTTPConnection(BASE[7:], timeout=20)) as conn:
        conn.request('POST', '/api/'+namespace+method, json.dumps(payload).encode(), headers)
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f'DSH {method}: HTTP {response.status}')
        result = json.load(response)['result']
        if not result['ok']:
            raise RuntimeError(f'DSH {method} failed: '+str(result.get('error'))[:500])
        return result['value']


async def _events(rpc, sid, start, end):
    """Read one pinned snapshot, including earlier pages of long turns."""
    if end <= start:
        return []
    req = dict(address={'kind': 'session', 'sessionId': sid}, maxMessages=100, throughSeq=end)
    by_seq = {}
    while True:
        page = await rpc('events', req)
        rows = [r['event'] for r in page['records']]
        if not rows or page['cursor'] != end:
            raise RuntimeError('Incomplete DSH history')
        by_seq.update((r['seq'], r) for r in rows if start < r['seq'] <= end)
        first = min(r['seq'] for r in rows)
        if first <= start+1:
            break
        if not page['hasMore'] or first >= req.get('beforeSeq', end+1):
            raise RuntimeError('Incomplete DSH page')
        req['beforeSeq'] = first
    if len(by_seq) != end-start:
        raise RuntimeError('Missing DSH events')
    return [by_seq[k] for k in sorted(by_seq)]


def _text(message):
    parts = message['content']
    if isinstance(parts, str):
        return parts
    return ''.join(p['text'] for p in parts if p['type'] == 'text')


async def run(s, prompt, save, event):
    if s['auth'] != 'default' or s['tools'] != 'preset':
        raise ValueError('DSH requires default authentication and explicit --tools preset (includes shell)')
    preset = PRESET.read_bytes()
    markers = ['You are a helpful software engineer assistant.']
    fingerprint = hashlib.sha256(preset).hexdigest()
    if fingerprint != '871546e3862217e6c74ac80d34a5a5bc809f152802a4dcc5c6b77d79b92ff716' or fingerprint != s.get('preset_sha256', fingerprint):
        raise RuntimeError('Check Liangshen preset before use')
    if s.get('base_url',BASE)!=BASE:
        raise RuntimeError('DSH endpoint changed')
    cookie = await asyncio.to_thread(_login)

    async def rpc(method, req=None):
        return await asyncio.to_thread(_rpc, cookie, method, req)

    catalog = await rpc('modelCatalog')
    selected = catalog['default']
    provider = s.get('provider') or selected['provider']
    choice = dict(provider=provider, model=s['model'], reasoningEffort=s['effort'])
    matches = [m for group in catalog['groups'] if group['id'] == provider
               for m in group['models'] if m['id'] == s['model']]
    if not matches or not any(e['id'] == s['effort'] for e in matches[0].get('reasoning', {}).get('efforts', [])):
        raise ValueError('DSH model or effort unavailable')
    fresh = not s.get('session_id')
    if fresh:
        # selectModel also writes the global default. Never use it for this adapter.
        if selected != choice:
            raise ValueError('DSH Web default differs from requested model or effort')
        if not any(p['id']=='liangshen' and not p.get('broken') for p in (await rpc('roster'))['presets']):
            raise RuntimeError('missing Liangshen')
        if any(os.path.normcase(i.get('cwd','') or '')==os.path.normcase(s['cwd']) and i.get('blank') for i in (await rpc('list',{}))['items']):
            raise RuntimeError('check existing blank session')
        created = await rpc('create', dict(cwd=s['cwd'], agentPreset='liangshen'))
        if created.get('agentPreset') != 'liangshen':
            raise RuntimeError('DSH did not create Liangshen session')
        s.update(session_id=created['sessionId'], provider=provider, preset_sha256=fingerprint,
                 owns_runtime=False, base_url=BASE)
        save()
    sid = s['session_id']
    target = {'sessionId': sid}
    state = await rpc('state', target)
    cursor = state['cursor']
    if state['running'] or state['queue'] or state['pendingInput']:
        raise RuntimeError('DSH session busy')
    if not fresh and not s.get('dsh_verified') and 'dsh_cursor' not in s:
        rows=await _events(rpc,sid,2,cursor)
        if (rows and all(r['type'] in ('agent/inbox/spliced','turn/start','turn/end','session/end-seed') for r in rows)
            and all(r['data']['reason']['kind']=='error' for r in rows if r['type']=='turn/end')
            and any(r['type']=='turn/end' for r in rows)):
            fresh=True  # prior attempt failed before user/message and request/header
    if not fresh and not s.get('dsh_verified') and s.get('dsh_cursor')==s['start_cursor']:
        rows=await _events(rpc,sid,s['start_cursor'],cursor)
        # Resume only our own cancelled prompt for this unchanged board.
        if ([r['type'] for r in rows]==[
                'agent/inbox/spliced','turn/start','agent/inbox/spliced','step/start',
                'user/message','session-log-deepseek/delivery-accepted',
                'assistant/message','step/end','turn/end']
            and rows[4]['data']['source'].get('rpcId')==s['request_id']
            and _text(rows[4]['data'])==prompt
            and rows[6]['data'].get('interrupted') is True
            and rows[1]['data']['turn']==rows[6]['data']['turn']==rows[-1]['data']['turn']
            and rows[-1]['data']['reason']=={'kind':'aborted','reason':{'kind':'user'}}):
            s.update(dsh_verified=True,dsh_cursor=cursor)
        if (rows and all(r['type'] in ('agent/inbox/spliced','turn/start','turn/end','session/end-seed') for r in rows)
            and any(r['type']=='turn/end' for r in rows)
            and all(r['data']['reason']['kind']=='error' for r in rows if r['type']=='turn/end')):
            s.update(dsh_verified=True,dsh_cursor=cursor)
    if not fresh:
        if not s.get('dsh_verified') or cursor < s['dsh_cursor']:
            raise RuntimeError('DSH history missing or previous turn was not verified')
        # Titles and bookkeeping may be recorded after turn/end; reject foreign turns or model changes.
        for row in await _events(rpc, sid, s['dsh_cursor'], cursor):
            if row['type'] in ('model/selection', 'agent-preset/selected', 'turn/start',
                               'request/header', 'user/message', 'system/message'):
                raise RuntimeError('DSH session changed since previous turn')
    rid = str(uuid.uuid4())
    s.update(request_id=rid, start_cursor=cursor, dsh_verified=False, dsh_stop_confirmed=False)
    save()
    turn = None
    mine = False
    system = header = not fresh
    report = ''
    try:
        ack = await rpc('prompt', dict(**target, requestId=rid, mode='queue',
                                       content=[dict(type='text', text=prompt)]))
        if not ack['accepted']:
            raise RuntimeError('DSH prompt not accepted')
        while True:
            state = await rpc('state', target)
            for row in await _events(rpc, sid, cursor, state['cursor']):
                event(row)
                kind, data = row['type'], row['data']
                if kind == 'turn/start':
                    if turn is not None:
                        raise RuntimeError('Ambiguous DSH turn')
                    turn = data['turn']
                elif kind == 'user/message' and data['source']['kind'] in ('user', 'retry'):
                    mine = data['source'].get('rpcId') == rid and _text(data) == prompt and turn is not None
                    if not mine:
                        raise RuntimeError('DSH prompt mismatch')
                elif kind == 'request/header':
                    config = data['header']['config']
                    header = all(config.get(k) == v for k, v in choice.items())
                    if not header:
                        raise RuntimeError('DSH request route mismatch')
                elif kind == 'system/message':
                    system = all(marker in _text(data['message']) for marker in markers)
                elif kind == 'assistant/message' and data['turn'] == turn:
                    report = '' if data.get('interrupted') else _text(data['message'])
                elif kind == 'turn/end':
                    if not (mine and system and header and data['turn'] == turn
                            and data['reason']['kind'] == 'completed' and report.strip()):
                        raise RuntimeError('Unverified or failed DSH turn')
                    s.update(dsh_verified=True, dsh_cursor=row['seq'])
                    save()
                    return report
            cursor = state['cursor']
            if not state['running'] and not state['queue']:
                raise RuntimeError('DSH stopped without a verified answer')
            await asyncio.sleep(1)
    except asyncio.CancelledError:
        # Never cancel a queued or unrelated input on the shared runtime.
        try:
            state = await rpc('state', target)
            for row in await _events(rpc, sid, cursor, state['cursor']):
                if row['type'] in ('turn/start', 'turn/end'):
                    mine = False
                if row['type'] == 'user/message' and row['data']['source']['kind'] in ('user', 'retry'):
                    mine = row['data']['source'].get('rpcId') == rid
            if mine and state['running'] and not state['queue']:
                await rpc('cancel', target)
                for _ in range(6):
                    state = await rpc('state', target)
                    if not state['running'] and not state['queue']:
                        s['dsh_stop_confirmed'] = True
                        break
                    await asyncio.sleep(.2)
        except Exception:
            s['dsh_stop_confirmed'] = False
        save()
        raise

if __name__=='__main__':
    import sys
    key,effort=sys.argv[1:]
    path=Path(__file__).with_name(key+'.white.json')
    s=json.loads(path.read_text()) if path.exists() else dict(auth='default',tools='preset',model='deepseek-flash',effort=effort,cwd=str(path.parent))
    if s['effort']!=effort:
        raise ValueError('effort mismatch')
    def persist():
        path.write_text(json.dumps(s))
    def trace(row):
        with path.with_suffix('.log').open('a') as f:
            print(row['seq'],row['type'],file=f)
    answer=asyncio.run(asyncio.wait_for(run(s,sys.stdin.buffer.read().decode(),persist,trace),180))
    print(json.dumps([s['session_id'],answer]))
