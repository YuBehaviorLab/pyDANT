#!/usr/bin/env python3
"""Local cross-session Neuropixels review. Run with --help for data and launch options."""
import os
import sys
for key in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS','OMP_NUM_THREADS'):
    os.environ.setdefault(key,'1')
sys.dont_write_bytecode=True

import argparse
import json
import re
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, unquote
from urllib.request import urlopen

from sources import HERE, DEFAULT, inventory, prepare
from chains import Subject
import history

TEMPLATE=HERE/'template'
STATIC={'browser.js','plots.js','signals.js','agent.js','style.css','agent.css'}
TYPES={'.js':'text/javascript','.css':'text/css','.md':'text/plain','.html':'text/html'}

def read_subjects(path):
    units,probes=inventory(path)
    out={}
    unavailable={}
    for name,probe in probes.items():
        try:
            if not re.fullmatch(r'[A-Za-z0-9_-]+',name):raise ValueError('Unsupported name')
            rat=Subject(name,units[units.RatName.eq(name)])
            if probe!=rat.meta['probe']:raise ValueError('Probe metadata changed')
            out[name]=rat
        except (OSError,KeyError,ValueError) as exc:
            unavailable[name]=str(exc)
            print(f'{name} unavailable, check the input or rebuild with --prepare {name}. {exc}',file=sys.stderr)
    if not out:raise ValueError('No complete Neuropixels records with matching cached data for this table.')
    return out,unavailable

def make_handler(subjects,unavailable,path):
    roster=dict(rats={k:{f:v.meta[f] for f in ('name','probe','units','sessions','tracks','singletons','inferred')}
                      for k,v in subjects.items()},file=path.name,unavailable=list(unavailable))
    js='window.agentRoster='+json.dumps(roster,ensure_ascii=True).replace('<','\\u003c')+';'
    lock=threading.Lock()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def send(self,content,mime='text/plain',status=200):
            if isinstance(content,str):content=content.encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type',mime+'; charset=utf-8')
            self.send_header('Content-Length',str(len(content)))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Cross-Origin-Resource-Policy','same-origin')
            self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(content)
        def result(self,obj,status=200):
            self.send(json.dumps(obj,allow_nan=False,separators=(',',':')),'application/json',status)
        def dispatch(self,post=False):
            try:
                port=self.server.server_port
                hosts={f'127.0.0.1:{port}',f'localhost:{port}'}
                if self.headers.get('Host') not in hosts:return self.send('Local access only',status=403)
                url=unquote(urlsplit(self.path).path)
                if url=='/favicon.ico':return self.send(b'',status=204)
                if not post and url=='/health':
                    return self.result({'app':'dant_audit_agent','rats':list(subjects),'path':str(path)})
                if not post and url=='/':
                    self.send_response(302)
                    self.send_header('Location','/r/'+self.server.first+'/')
                    self.end_headers()
                    return
                parts=url.split('/',3)
                if len(parts)!=4 or parts[1]!='r' or parts[2] not in subjects:
                    return self.send('Unknown rat or route',status=404)
                rat,file=subjects[parts[2]],parts[3]
                if post:
                    if self.headers.get('Origin') not in {None,*('http://'+h for h in hosts)}:
                        return self.result({'error':'Use the local browser.'},403)
                    size=int(self.headers.get('Content-Length','0'))
                    if self.headers.get_content_type()!='application/json' or not 0<size<=4_000_000:
                        return self.result({'error':'Expected a JSON request under 4 MB.'},400)
                    req=json.loads(self.rfile.read(size))
                    if not isinstance(req,dict):raise ValueError('Invalid request')
                    if file=='analyze':out=rat.analyze(req)
                    elif file=='pair':out=rat.pair(req)
                    elif file=='history':
                        if len(req.get('tracks',[]))>max(100,len(rat.catalog['sessions'])):
                            raise ValueError('Select a single chain to inspect.')
                        with lock:out=history.compute(rat,req)
                    else:return self.result({'error':'Unknown action'},404)
                    return self.result(out)
                if file=='roster.js':return self.send(js,'text/javascript')
                if file in STATIC or file=='':src=TEMPLATE/(file or 'index.html')
                elif file=='README.md':src=HERE/file
                elif re.fullmatch(r'data/[a-zA-Z0-9_]+\.js',file):src=rat.folder/file
                else:return self.send('Unknown resource',status=404)
                self.send(src.read_bytes(),TYPES[src.suffix])
            except (BrokenPipeError,ConnectionResetError):pass
            except (OSError,KeyError,ValueError,TypeError) as e:self.result({'error':str(e)},400)
            except Exception:
                traceback.print_exc()
                self.result({'error':'Read failed. See the local Python log.'},500)
        def do_GET(self):self.dispatch()
        def do_POST(self):self.dispatch(True)
    return Handler

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--units',type=Path,default=DEFAULT,help='M2 Units.csv or a selection of complete rats from that export')
    p.add_argument('--port',type=int,default=8766)
    p.add_argument('--rat',help='Open this rat first')
    p.add_argument('--no-browser',action='store_true')
    p.add_argument('--prepare',nargs='+',metavar='RAT',help='Rebuild local data for named rats, or all, then exit')
    p.add_argument('--check',action='store_true',help='Validate names, metadata, identity assignments and proposal graphs, then exit')
    args=p.parse_args()
    path=args.units.expanduser().resolve()
    if args.prepare:
        from prepare import build
        names=list(inventory(path)[1]) if args.prepare==['all'] else args.prepare
        for name in names:
            prepare([name],path)
            build(name)
        return
    rats,bad=read_subjects(path)
    if args.check:
        for k,r in rats.items():
            res=r.analyze({'scope':'all'})
            for g in res['chains'].values():
                days=[r.units[x]['date'] for t in g['tracks'] for x in r.members[t]]
                assert len(days)==len(set(days))==g['days']
            print(k,len(r.units),'records,',len(r.days),'original tracks,',len(res['chains']),'proposed chains')
        if bad:raise SystemExit('Some rats need preparation')
        return
    first=args.rat or next(iter(rats))
    if first not in rats:p.error('Choose one of '+', '.join(rats))
    base='http://127.0.0.1:'+str(args.port)
    try:
        server=ThreadingHTTPServer(('127.0.0.1',args.port),make_handler(rats,bad,path))
    except OSError:
        try:
            with urlopen(base+'/health',timeout=2) as r:info=json.load(r)
            if info['app']!='dant_audit_agent' or info['path']!=str(path) or first not in info['rats']:raise ValueError()
        except Exception:
            p.error('Cannot use that port. Try --port 8767.')
        print('Already running',base)
        if not args.no_browser:webbrowser.open(base+'/r/'+first+'/')
        return
    server.first=first
    base='http://127.0.0.1:'+str(server.server_port)
    print('dant_audit_agent',base,'·',', '.join(rats),flush=True)
    if not args.no_browser:webbrowser.open(base+'/r/'+first+'/')
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=='__main__':main()
