"""Tiny local stand-in for eCW screens (NOT eCW: it only proves the detection logic and the
manager's behaviour against a real Chromium). Counts every HTTP request it receives."""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGES = {
    "/mobiledoc/jsp/webemr/index.jsp": "<html><body><div id='jellybean-panelLink4'>Reports</div>home</body></html>",
    "/mobiledoc/jsp/webemr/scheduler.jsp": "<html><body>scheduler without the menu</body></html>",
    "/mobiledoc/jsp/webemr/framed.jsp": "<html><body><iframe src='/mobiledoc/jsp/webemr/inner.jsp'></iframe></body></html>",
    "/mobiledoc/jsp/webemr/inner.jsp": "<html><body><div id='jellybean-panelLink4'>Reports</div></body></html>",
    "/mobiledoc/jsp/webemr/pwd_on_app.jsp": "<html><body><div id='jellybean-panelLink4'></div><input type='password'></body></html>",
    "/mobiledoc/jsp/login.jsp": "<html><body><input type='password' id='passwordField'><button>Log In</button></body></html>",
    "/mobiledoc/jsp/webemr/mfa.jsp": "<html><body>Please enter the verification code sent to your device</body></html>",
    "/blank": "<html><body></body></html>",
}


class MockEcw:
    def __init__(self):
        self.requests: list[str] = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                path = self.path.split("?")[0]
                outer.requests.append(path)
                body = PAGES.get(path)
                self.send_response(200 if body is not None else 404)
                self.send_header("content-type", "text/html")
                self.end_headers()
                self.wfile.write((body or "not found").encode())

            def log_message(self, *a):  # silence
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
