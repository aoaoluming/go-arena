"""Read-only spectator. No analysis data goes into the game database."""
import subprocess, time, sys, json
from cli import ROOT, load

KATA = ROOT / 'kata'

def evaluate(proc, g, ply):
    moves = [[m['color'], m['point']] for m in g['moves'][:ply]]
    if moves and moves[-1][1] == 'RESIGN':
        return None
    req = dict(id=str(ply), moves=moves, komi=g['komi'], boardXSize=g['size'],
               boardYSize=g['size'], includeOwnership=True,
               rules=dict(ko='POSITIONAL',scoring='AREA',tax='NONE',
                          suicide=False,hasButton=False))
    proc.stdin.write(json.dumps(req)+'\n')
    proc.stdin.flush()
    while True:
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError('KataGo disconnected')
        r = json.loads(line)
        if 'error' in r or r.get('id') != str(ply):
            raise RuntimeError(line[:500])
        if 'warning' in r:
            print(line,flush=True)
            continue
        info = r['rootInfo']
        return dict(black=round(info['winrate']*100,2),lead=round(info['scoreLead'],2),
                    visits=info['visits'],best=next((m['move'] for m in r['moveInfos'] if m['order']==0),None),
                    ownership=[round(x*100) for x in r['ownership']])

def run(key):
    g=load(key)
    path=ROOT/(g['id']+'.analysis.json')
    rows=json.loads(path.read_text()) if path.exists() else []
    with subprocess.Popen([KATA/'katago.exe','analysis','-config','arena.cfg','-model','model.bin.gz'],
                          cwd=KATA,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding='utf8') as proc:
        try:
            while True:
                g=load(key)
                for ply in range(len(rows),len(g['moves'])+1):
                    row=evaluate(proc,g,ply)
                    rows.append(row if row else rows[-1])
                    tmp=path.with_suffix('.tmp')
                    tmp.write_text(json.dumps(rows,separators=(',',':')),encoding='utf8')
                    for attempt in range(10):
                        try:
                            tmp.replace(path)
                            break
                        except PermissionError:
                            if attempt==9: raise
                            time.sleep(.05)
                    print(ply,rows[-1]['black'],rows[-1]['lead'],flush=True)
                if g['result'] or (ROOT/(key+'.analysis.stop')).exists():
                    return
                time.sleep(.6)
        finally:
            proc.stdin.close()

if __name__=='__main__':
    run(sys.argv[1])
