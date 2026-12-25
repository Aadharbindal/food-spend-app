# Local-only static server that also saves rendered frames POSTed to /save/<name>.
import http.server, os, re
class H(http.server.SimpleHTTPRequestHandler):
    def do_POST(s):
        n=os.path.basename(s.path)
        ok=re.fullmatch(r'[\w-]+\.png',n)
        d=s.rfile.read(int(s.headers['Content-Length']))
        if ok: open('out/'+n,'wb').write(d)
        s.send_response(200 if ok else 400); s.end_headers()
    def end_headers(s): s.send_header('Cache-Control','no-store'); super().end_headers()
    def log_message(s,*a): pass
http.server.ThreadingHTTPServer(('127.0.0.1',8791),H).serve_forever()
