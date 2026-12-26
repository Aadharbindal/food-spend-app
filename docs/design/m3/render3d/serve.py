# Local-only static server that also saves rendered frames POSTed to /save/<name>.
import http.server, os, re

PORT = 8791
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
MAX_BYTES = 20 * 1024 * 1024
PNG = b"\x89PNG\r\n\x1a\n"


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_POST(self):
        """Save one frame. Other websites open in the browser must not be able to write files."""
        host, length = self.headers.get("Host", ""), self.headers.get("Content-Length", "")
        name = re.fullmatch(r"/save/([\w-]+\.png)", self.path, re.ASCII)
        if host not in HOSTS or self.headers.get("Origin") != f"http://{host}":
            return self.reply(403)
        if not name or not re.fullmatch(r"[0-9]{1,9}", length) or int(length) > MAX_BYTES:
            return self.reply(400)
        data = self.rfile.read(int(length))
        if not data.startswith(PNG):
            return self.reply(415)
        with open(os.path.join("out", name[1]), "wb") as frame:
            frame.write(data)
        self.reply(200)

    def reply(self, status):
        self.close_connection = True  # a refused body is left unread
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
