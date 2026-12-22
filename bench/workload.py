"""Deterministic offline fixtures. All modes rebuild the same sources."""
from pathlib import Path
import sys

TEST = '''
import unittest, json, random
class TestIndex(unittest.TestCase):
    def test_index(self):
        rng = random.Random(42)
        for _ in range(45):
            rows = [{"id": i, "price": rng.randrange(100000), "tag": str(i % 33)} for i in range(2200)]
            records = json.loads(json.dumps(rows))
            self.assertEqual(rows, records)
            keys = sorted((r["price"], r["id"]) for r in records)
            self.assertEqual(len(dict.fromkeys(keys)), len(rows))
if __name__ == "__main__": unittest.main()
'''

SERVER = '''
import errno, os, socket, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ready")
    def log_message(self,*args): pass
try:
    srv = HTTPServer(("127.0.0.1", int(os.environ.get("PORT","3000"))), Handler)
except OSError as ex:
    if ex.errno != errno.EADDRINUSE: raise
    print("bind-retry",flush=True)
    srv = HTTPServer(("127.0.0.1",0), Handler)
with srv:
    t = threading.Thread(target=srv.handle_request,daemon=True)
    t.start()
    with socket.create_connection(srv.server_address,timeout=3) as c:
        c.sendall(b"GET / HTTP/1.0\\r\\nHost: localhost\\r\\n\\r\\n")
        assert c.makefile("rb").read().endswith(b"ready")
    t.join()
    time.sleep(.12)
'''

def fixtures(root: Path, count: int):
    for i in range(count):
        folder = root / str(i)
        folder.mkdir()
        (folder/'test_index.py').write_text(TEST)
        (folder/'serve.py').write_text(SERVER)
        if i % 2 == 0:
            for j in range(16):
                (folder/f'm{j}.ts').write_text(
                    'type Row<T> = {id: number, data: T, tags: string[]};\n'
                    'type Index<T> = { [K in keyof T]?: (v: T[K]) => string };\n' +
                    ''.join(f'''export function map{k}(r: Row<{{x{k}: number, text: string}}>) {{
    const index: Index<typeof r.data> = {{x{k}: n => String(n + r.id), text: s => s.trim()}};
    return r.tags.map(tag => tag + index.x{k}!(r.data.x{k}));
}}
''' for k in range(45)))
            (folder/'tsconfig.json').write_text('{"compilerOptions":{"strict":true,"skipLibCheck":true,"target":"es2020","outDir":"dist"}}')
        else:
            for j in range(12):
                (folder/f'f{j}.c').write_text(''.join(f'''
long score_{j}_{k}(const int *a, int n) {{
    long s = {j};
    for (int i=0; i<n; ++i) {{
        if (a[i] > {k}) s += (long)a[i]*{k+1};
        else s -= a[i] / {k+2};
    }}
    return s;
}}
''' for k in range(42)))
            (folder/'Makefile').write_text('CFLAGS=-O2\nall: ' + ' '.join(f'f{j}.o' for j in range(12))+'\n')

def tasks(i):
    build = ('tsc','medium',['tsc','-p','.']) if i%2 == 0 else ('cc','heavy',['make','-Bs','-j4'])
    return [build, ('tests','light',[sys.executable,'test_index.py']),
            ('http','light',[sys.executable,'serve.py'])]
