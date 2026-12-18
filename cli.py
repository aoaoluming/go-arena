import argparse, json, sqlite3, time, uuid
from pathlib import Path
from contextlib import closing

ROOT = Path(__file__).resolve().parent
DB = ROOT / 'games.sqlite'
COL = 'ABCDEFGHJKLMNOPQRST'
MODELS = ['gpt-6.3-astra', 'deepseek-flash']

def new(n=19):
    return dict(id=uuid.uuid4().hex[:12], size=n, board='.'*n**2, turn='B',
                moves=[], result=None, komi=7.5, captures={'B':0,'W':0})

def group(board,n,i):
    todo, seen, edges = [i], {i}, set()
    while todo:
        j = todo.pop()
        for k in (j-n,j+n,j-1,j+1):
            if not 0<=k<n*n or abs(j%n-k%n)>1:
                continue
            if board[k]!=board[i]:
                edges.add(board[k])
            elif k not in seen:
                seen.add(k)
                todo.append(k)
    return seen, edges

def score(g):
    b,n = g['board'],g['size']
    s={'B':b.count('B'),'W':b.count('W')+g['komi']}
    empty={i for i,x in enumerate(b) if x=='.'}
    while empty:
        region,edges=group(b,n,next(iter(empty)))
        empty-=region
        if len(edges)==1:
            s[edges.pop()]+=len(region)
    return s

def move(g,c,p,seconds=None):
    if g['result'] or g['turn']!=c:
        raise ValueError('finished or wrong turn')
    n,b,other=g['size'],list(g['board']),'W' if c=='B' else 'B'
    p=p.strip().upper()
    taken=[]
    if p=='RESIGN':
        g['result']=other+'+R'
    elif p=='PASS':
        if g['moves'] and g['moves'][-1]['point']=='PASS':
            s=g['score']=score(g)
            g['result']=max(s,key=s.get)+'+'+str(abs(s['B']-s['W']))
    else:
        if p[:1] not in list(COL[:n]) or p[1:] not in map(str,range(1,n+1)):
            raise ValueError('invalid coordinate')
        i=(n-int(p[1:]))*n+COL.index(p[0])
        if b[i]!='.':
            raise ValueError('occupied')
        b[i]=c
        for j in (i-n,i+n,i-1,i+1):
            if 0<=j<n*n and abs(i%n-j%n)<=1 and b[j]==other:
                stones,edges=group(b,n,j)
                if '.' not in edges:
                    for k in stones:
                        b[k]='.'
                        taken.append(k)
        if '.' not in group(b,n,i)[1]:
            raise ValueError('suicide')
        if any(m['board']==''.join(b) for m in g['moves']):
            raise ValueError('positional superko')
    g['captures'][c]+=len(taken)
    g['board']=''.join(b)
    g['moves'].append(dict(color=c,point=p,board=g['board'],taken=taken,seconds=seconds,time=time.time()))
    g['turn']=None if g['result'] else other
    return g

def save(g,expected=None):
    with closing(sqlite3.connect(DB,timeout=10)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS games(id TEXT PRIMARY KEY,ply INTEGER,data TEXT)')
        row=(len(g['moves']),json.dumps(g),g['id'])
        if expected is None:
            db.execute('INSERT INTO games(ply,data,id) VALUES(?,?,?)',row)
        elif not db.execute('UPDATE games SET ply=?,data=? WHERE id=? AND ply=?',(*row,expected)).rowcount:
            raise ValueError('stale position')
    return g

def load(key):
    with closing(sqlite3.connect(DB)) as db:
        row=db.execute('SELECT data FROM games WHERE id=?',(key,)).fetchone()
    if not row:
        raise ValueError('unknown game')
    return json.loads(row[0])

def diagram(g):
    n,b=g['size'],g['board']
    return '   '+' '.join(COL[:n])+'\n'+'\n'.join(f'{n-y:2} '+' '.join(b[y*n:y*n+n]) for y in range(n))

def sgf(g):
    n=g['size']
    out=f"(;GM[1]FF[4]CA[UTF-8]SZ[{n}]KM[7.5]"
    if 'players' in g:
        client='Claude Code' if g.get('white_backend')=='claude' else 'Liangshen'
        out+=f'PB[gpt-6.3-astra]PW[DeepSeek Flash - {client}]'
    if g['result']:
        out+='RE['+g['result']+']'
    for m in g['moves']:
        p=m['point']
        if p=='RESIGN':
            break
        xy='' if p=='PASS' else chr(97+COL.index(p[0]))+chr(97+n-int(p[1:]))
        out+=f";{m['color']}[{xy}]"
    return out+')'

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(required=True,dest='op')
    sub.add_parser('new').add_argument('--size',type=int,choices=[9,13,19],default=19)
    for op in ('show','play','sgf','watch'):
        cmd=sub.add_parser(op)
        cmd.add_argument('id')
        if op=='watch':
            cmd.add_argument('--port',type=int,default=18765)
        if op=='play':
            cmd.add_argument('color',choices=['B','W'])
            cmd.add_argument('point')
            cmd.add_argument('--ply',type=int)
    a=parser.parse_args()
    try:
        g=save(new(a.size)) if a.op=='new' else load(a.id)
        if a.op=='play':
            ply=len(g['moves']) if a.ply is None else a.ply
            if ply!=len(g['moves']):
                raise ValueError('stale position')
            save(move(g,a.color,a.point),ply)
        if a.op=='watch':
            from watch import serve
            serve(g['id'],a.port)
        elif a.op=='sgf':
            print(sgf(g))
        else:
            print(json.dumps({**g,'ply':len(g['moves']),'diagram':diagram(g),
                              'moves':[m['point'] for m in g['moves']]}))
    except (ValueError,sqlite3.Error) as e:
        parser.exit(1,json.dumps(dict(error=str(e)))+'\n')
