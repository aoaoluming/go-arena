from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from cli import ROOT,load,sgf,json

def serve(key,port=18765):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_GET(self):
            g=load(key)
            if self.path=='/':
                data,mime=(ROOT/'board.html').read_text(encoding='utf8').replace('/*SPECTATOR*/',(ROOT/'spectator.js').read_text(encoding='utf8')),'text/html'
            elif self.path=='/game':
                g['paused']=(ROOT/(key+'.pause')).exists()
                cache=ROOT/(key+'.analysis.json')
                if cache.exists():
                    g['analysis']=json.loads(cache.read_bytes())
                data,mime=json.dumps(g),'application/json'
            elif self.path=='/'+key+'.sgf':
                data,mime=sgf(g),'application/x-go-sgf'
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Type',mime+'; charset=utf-8')
            self.end_headers()
            self.wfile.write(data.encode())
    ThreadingHTTPServer(('127.0.0.1',port),Handler).serve_forever()
