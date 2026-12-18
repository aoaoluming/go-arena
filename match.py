import argparse,json,shutil,subprocess,time,sys
from cli import ROOT,MODELS,load,move,save,sgf,diagram

def verify_white(effort):
    from pathlib import Path
    home=Path.home()
    check="""import sys,pathlib
sys.path.insert(0,str(pathlib.Path.home()/'.codex/skills/agent-discuss/scripts'))
import dsh_adapter as d
catalog=d._rpc(d._login(),'modelCatalog',None)
levels=[e['id'] for group in catalog['groups'] if group['id']=='deepseek-official'
        for model in group['models'] if model['id']=='deepseek-flash'
        for e in model['reasoning']['efforts']]
if sys.argv[1] not in levels:
    sys.exit('Unsupported Flash effort. Available: '+', '.join(levels))
if catalog['default']!=dict(provider='deepseek-official',model='deepseek-flash',reasoningEffort=sys.argv[1]):
    sys.exit('DSH default mismatch. Use boot.py with the same effort on a free port 13080.')
"""
    result=subprocess.run([home/'.local/share/agent-manager/venv/Scripts/python.exe','-I','-B','-c',check,effort])
    if result.returncode:
        sys.exit(result.returncode)

def ask(g,prompt):
    c=g['turn']
    session=g['sessions'].get(c)
    if c=='W' and g.get('white_backend','dsh')=='dsh':
        from pathlib import Path
        python=Path.home()/'.local/share/agent-manager/venv/Scripts/python.exe'
        data=subprocess.check_output([python,'-I','-B',ROOT/'white.py',g['id'],g['players']['W']],input=prompt.encode(),timeout=220)
        sid,answer=json.loads(data)
        if session and session!=sid:
            raise ValueError('white session mismatch')
        g['sessions'][c]=sid
        return answer.strip().upper().strip('.。 *'+chr(96))
    backend,model,effort=('codex',MODELS[0],g['players']['B']) if c=='B' else ('claude',MODELS[1],g['players']['W'])
    args=['resume',session] if session else [
        'ask',backend,'--model',model,'--effort',effort,'--auth','hub','--tools','none','--timeout','180']
    r=subprocess.run([shutil.which('agent.cmd'),*args,'--wait'],input=prompt.encode(),
                     capture_output=True,cwd=ROOT,timeout=230)
    if not r.stderr.strip():
        raise RuntimeError(r.stdout.decode()[:900])
    meta=json.loads(r.stderr.decode().splitlines()[0])
    print(meta['id'],meta['round'],flush=True)
    if r.returncode:
        raise RuntimeError(r.stdout.decode()[:900])
    from pathlib import Path
    receipt=Path.home()/'.cache/codex/tmp/agent-manager'/meta['id']/f"round-{meta['round']}"/'meta.json'
    record=json.loads(receipt.read_text(encoding='utf8'))
    if isinstance(record,list):
        record=record[0]
    expected=dict(backend=backend,reported_model=model,effort=effort,status='completed',
                  id=session or meta['id'],round=meta['round'],auth='hub')
    if any(record.get(k)!=v for k,v in expected.items()) or not r.stdout.strip():
        raise RuntimeError(f'{backend} receipt mismatch or empty reply')
    g['sessions'][c]=meta['id']
    return r.stdout.decode().strip().upper().strip('.。 *' + chr(96))

def run(key,white,limit,backend="dsh",black="medium"):
    g=load(key)
    if g['result']:
        return
    if 'players' in g and g.get('white_backend','dsh')!=backend:
        raise ValueError('white backend changed')
    if 'players' in g and g['players']['B']!=black:
        raise ValueError('black effort changed')
    if backend=='claude' and white not in ('low','medium','high','max'):
        raise ValueError('unsupported Claude effort')
    if backend=='dsh' and (g['turn']=='W' or limit>1):
        verify_white(white)
    if 'players' not in g:
        g.update(players={'B':black,'W':white},sessions={},white_backend=backend)
        save(g,len(g["moves"]))
    elif g['players']['W']!=white:
        if 'W' in g['sessions']:
            raise ValueError('effort changed')
        g['players']['W']=white
    for _ in range(limit):
        if g['result'] or (ROOT/(key+'.pause')).exists():
            break
        ply=len(g['moves'])
        c=g['turn']
        start=time.monotonic()
        prompt=f"""Play Go to win. Game {key}, ply {ply}, you are {c}. B black W white . empty.
Area scoring, white komi 7.5, positional superko, capture dead stones before two passes.
No tools, files, shell, delegation, messages or external help. Respond ONLY with one GTP coordinate (skip I), PASS or RESIGN.
Last moves: {' '.join(m['color']+':'+m['point'] for m in g['moves'][-12:])}
{diagram(g)}"""
        for attempt in range(3):
            p=ask(g,prompt)
            try:
                move(g,c,p,round(time.monotonic()-start,2))
                break
            except ValueError as e:
                prompt+=f'\nRejected: {e}. Return only a legal move.'
        else:
            raise ValueError('three rejected answers')
        save(g,ply)
        print(key,ply+1,c,p,g['result'],flush=True)
        (ROOT/(key+'.sgf')).write_text(sgf(g),encoding='utf8')

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('id')
    ap.add_argument('--black',default='medium',choices=['low','medium','high'])
    ap.add_argument('--white',default='medium',choices=['low','medium','high','max','off'])
    ap.add_argument('--white-backend',choices=['dsh','claude'],default='dsh')
    ap.add_argument('--limit',type=int,default=500)
    a=ap.parse_args()
    run(a.id,a.white,a.limit,a.white_backend,a.black)
