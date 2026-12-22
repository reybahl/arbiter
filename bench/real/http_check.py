"""Start a real loopback static server and check the package README over HTTP."""
import errno
import http.client
from http.server import HTTPServer, SimpleHTTPRequestHandler
import json
import os
from pathlib import Path
import threading

class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

file = next(p for p in (Path('README.md'), Path('README.rst')) if p.is_file())
expected = file.read_bytes()
requested = int(os.environ.get('PORT', 3000))
retry = 0
try:
    server = HTTPServer(('127.0.0.1', requested), Handler)
except OSError as exc:
    if exc.errno != errno.EADDRINUSE:
        raise
    retry = 1
    server = HTTPServer(('127.0.0.1', 0), Handler)
with server:
    thread = threading.Thread(target=server.serve_forever, args=(.005,), daemon=True)
    thread.start()
    try:
        for _ in range(12):
            c = http.client.HTTPConnection(*server.server_address, timeout=4)
            c.request('GET','/'+file.name)
            response = c.getresponse()
            if response.status != 200 or response.read()!=expected:
                raise ValueError('README response mismatch')
            c.close()
    finally:
        server.shutdown()
        thread.join()
    print(json.dumps(dict(port=server.server_port, retry=retry, redirected=int(requested!=3000))))
