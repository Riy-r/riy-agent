"""One-time Google consent for YouTube read-only and Analytics read-only.

Run on the server (in the remote desktop), then open the printed link in the server's browser:
  cd ~/riy-agent/agent_ops && .venv/bin/python yt_consent.py

It listens on http://localhost:8765 for Google's reply, exchanges the code, and saves
agent_ops/yt_token.json (chmod 600). No password is ever read or stored.
"""
import json
import secrets
import sys
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLIENT = HERE / "oauth_client.json"
TOKEN = HERE / "yt_token.json"
PORT = 8765
REDIRECT = f"http://localhost:{PORT}/"
SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]


def main():
    cfg = json.loads(CLIENT.read_text(encoding="utf-8"))["installed"]
    state = secrets.token_urlsafe(16)
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": cfg["client_id"], "redirect_uri": REDIRECT, "response_type": "code",
        "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent", "state": state,
    })
    result = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            if q.get("state") != state or "code" not in q:
                result["error"] = q.get("error", "bad state or no code")
            else:
                result["code"] = q["code"]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h3>تم. يمكنك إغلاق هذه الصفحة.</h3>".encode("utf-8"))

        def log_message(self, *a):
            pass

    print("افتح هذا الرابط في متصفح السيرفر ووافق على الصلاحيات:\n")
    print(url, "\n", flush=True)
    server = HTTPServer(("127.0.0.1", PORT), Handler)
    while "code" not in result and "error" not in result:
        server.handle_request()
    server.server_close()
    if "error" in result:
        sys.exit(f"فشلت الموافقة: {result['error']}")

    data = urllib.parse.urlencode({
        "code": result["code"], "client_id": cfg["client_id"], "client_secret": cfg["client_secret"],
        "redirect_uri": REDIRECT, "grant_type": "authorization_code",
    }).encode()
    with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=data), timeout=30) as r:
        tok = json.loads(r.read())
    if "refresh_token" not in tok:
        sys.exit("Google لم يُعد refresh_token. أعد المحاولة بعد إزالة الوصول من حسابك في إعدادات Google.")
    TOKEN.write_text(json.dumps({"refresh_token": tok["refresh_token"], "scopes": SCOPES}, indent=2), encoding="utf-8")
    TOKEN.chmod(0o600)
    print("تم حفظ الموافقة في agent_ops/yt_token.json")


if __name__ == "__main__":
    main()
