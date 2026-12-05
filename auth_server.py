#!/usr/bin/env python3
"""
Lightweight standalone authentication server for Nginx auth_request.
Provides a separate HTML login screen and signed session cookies
with zero external dependencies (Python 3 standard library only).
"""

import argparse
import getpass
import hashlib
import hmac
import html
import os
import secrets
import sys
import time
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

# Configuration from environment
AUTH_HOST = os.environ.get("AUTH_HOST", "127.0.0.1")
AUTH_PORT = int(os.environ.get("AUTH_PORT", "9000"))
AUTH_USERNAME = os.environ.get("AUTH_USERNAME", "admin")
AUTH_PASSWORD_HASH = os.environ.get("AUTH_PASSWORD_HASH", "")
SESSION_SECRET = os.environ.get("SESSION_SECRET", "")
SESSION_TTL_SECONDS = int(os.environ.get("SESSION_TTL_SECONDS", "86400"))
COOKIE_NAME = os.environ.get("COOKIE_NAME", "hermes_session")
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "true").lower() in ("1", "true", "yes")
LOGIN_PREFIX = os.environ.get("LOGIN_PREFIX", "/_auth").rstrip("/")

# Simple in-memory rate limiting per client IP
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 300
_failed_attempts: dict[str, list[float]] = {}


def hash_password(password: str, iterations: int = 260000) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iter_str, salt_hex, hash_hex = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


def sign_session(username: str, expires_at: int) -> str:
    payload = f"{username}|{expires_at}"
    sig = hmac.new(
        SESSION_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return f"{payload}|{sig}"


def verify_session(token: str) -> str | None:
    if not token or not SESSION_SECRET:
        return None
    try:
        parts = token.split("|")
        if len(parts) != 3:
            return None
        username, exp_str, sig = parts
        expires_at = int(exp_str)
        if time.time() > expires_at:
            return None
        payload = f"{username}|{expires_at}"
        expected_sig = hmac.new(
            SESSION_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        if not hmac.compare_digest(username, AUTH_USERNAME):
            return None
        return username
    except Exception:
        return None


def safe_next_url(raw_next: str | None) -> str:
    if not raw_next:
        return "/"
    parsed = urlparse(raw_next)
    if parsed.scheme or parsed.netloc:
        return "/"
    path = raw_next.strip()
    if not path.startswith("/") or path.startswith("//"):
        return "/"
    if path.startswith(LOGIN_PREFIX):
        return "/"
    return path


def render_login_page(next_url: str, error_msg: str = "") -> bytes:
    error_html = (
        f'<div class="error">{html.escape(error_msg)}</div>' if error_msg else ""
    )
    escaped_next = html.escape(next_url, quote=True)
    escaped_action = html.escape(f"{LOGIN_PREFIX}/login", quote=True)
    page = f"""<!DOCTYPE html>
<html lang="nl">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Hermes Login</title>
  <style>
    :root {{
      --bg: #0b0f17;
      --card: #131a26;
      --border: #243044;
      --text: #e6edf7;
      --muted: #8b9bb4;
      --accent: #4f8cff;
      --accent-hover: #3b77eb;
      --danger-bg: rgba(239, 68, 68, 0.12);
      --danger-border: rgba(239, 68, 68, 0.35);
      --danger-text: #fca5a5;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      background: radial-gradient(circle at top, #172033 0%, var(--bg) 60%);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      padding: 1rem;
    }}
    .card {{
      width: 100%;
      max-width: 380px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 2rem;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.45);
    }}
    .brand {{
      display: flex;
      align-items: center;
      gap: 0.65rem;
      margin-bottom: 0.35rem;
    }}
    .dot {{
      width: 10px;
      height: 10px;
      border-radius: 50%;
      background: var(--accent);
      box-shadow: 0 0 12px var(--accent);
    }}
    h1 {{
      font-size: 1.25rem;
      font-weight: 600;
      margin: 0;
    }}
    p.sub {{
      margin: 0 0 1.5rem 0;
      color: var(--muted);
      font-size: 0.9rem;
    }}
    .error {{
      background: var(--danger-bg);
      border: 1px solid var(--danger-border);
      color: var(--danger-text);
      padding: 0.7rem 0.85rem;
      border-radius: 8px;
      font-size: 0.875rem;
      margin-bottom: 1rem;
    }}
    label {{
      display: block;
      font-size: 0.85rem;
      color: var(--muted);
      margin-bottom: 0.35rem;
    }}
    input[type="text"],
    input[type="password"] {{
      width: 100%;
      padding: 0.7rem 0.85rem;
      margin-bottom: 1rem;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: #0d131d;
      color: var(--text);
      font-size: 0.95rem;
      outline: none;
    }}
    input:focus {{
      border-color: var(--accent);
    }}
    button {{
      width: 100%;
      padding: 0.75rem;
      border: none;
      border-radius: 8px;
      background: var(--accent);
      color: #fff;
      font-size: 0.95rem;
      font-weight: 600;
      cursor: pointer;
      transition: background 0.15s ease;
    }}
    button:hover {{
      background: var(--accent-hover);
    }}
  </style>
</head>
<body>
  <main class="card">
    <div class="brand">
      <span class="dot"></span>
      <h1>Hermes Webinterface</h1>
    </div>
    <p class="sub">Log in om toegang te krijgen tot je VPS-omgeving.</p>
    {error_html}
    <form method="post" action="{escaped_action}">
      <input type="hidden" name="next" value="{escaped_next}" />
      <label for="username">Gebruikersnaam</label>
      <input id="username" name="username" type="text" autocomplete="username" required autofocus />
      <label for="password">Wachtwoord</label>
      <input id="password" name="password" type="password" autocomplete="current-password" required />
      <button type="submit">Inloggen</button>
    </form>
  </main>
</body>
</html>"""
    return page.encode("utf-8")


class AuthHandler(BaseHTTPRequestHandler):
    server_version = "HermesAuth/1.0"

    def log_message(self, format: str, *args) -> None:
        sys.stderr.write(f"[hermes-auth] {self.client_address[0]} - {format % args}\n")

    def _client_ip(self) -> str:
        forwarded = self.headers.get("X-Real-IP") or self.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return self.client_address[0]

    def _get_session_user(self) -> str | None:
        cookie_header = self.headers.get("Cookie", "")
        if not cookie_header:
            return None
        c = cookies.SimpleCookie()
        try:
            c.load(cookie_header)
        except Exception:
            return None
        if COOKIE_NAME not in c:
            return None
        return verify_session(c[COOKIE_NAME].value)

    def _is_rate_limited(self, ip: str) -> bool:
        now = time.time()
        attempts = [t for t in _failed_attempts.get(ip, []) if now - t < LOCKOUT_SECONDS]
        _failed_attempts[ip] = attempts
        return len(attempts) >= MAX_FAILED_ATTEMPTS

    def _record_failure(self, ip: str) -> None:
        now = time.time()
        attempts = [t for t in _failed_attempts.get(ip, []) if now - t < LOCKOUT_SECONDS]
        attempts.append(now)
        _failed_attempts[ip] = attempts

    def _clear_failures(self, ip: str) -> None:
        _failed_attempts.pop(ip, None)

    def _build_cookie_header(self, value: str, max_age: int) -> str:
        parts = [
            f"{COOKIE_NAME}={value}",
            "Path=/",
            "HttpOnly",
            "SameSite=Lax",
            f"Max-Age={max_age}",
        ]
        if COOKIE_SECURE:
            parts.append("Secure")
        return "; ".join(parts)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == f"{LOGIN_PREFIX}/verify":
            user = self._get_session_user()
            if user:
                self.send_response(200)
                self.send_header("X-Auth-User", user)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
            else:
                self.send_response(401)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
            return

        if path == f"{LOGIN_PREFIX}/login":
            qs = parse_qs(parsed.query)
            next_url = safe_next_url(qs.get("next", ["/"])[0])
            if self._get_session_user():
                self.send_response(303)
                self.send_header("Location", next_url)
                self.end_headers()
                return
            body = render_login_page(next_url)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == f"{LOGIN_PREFIX}/logout":
            self.send_response(303)
            self.send_header("Set-Cookie", self._build_cookie_header("", 0))
            self.send_header("Location", f"{LOGIN_PREFIX}/login")
            self.end_headers()
            return

        if path == "/healthz":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"ok")
            return

        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == f"{LOGIN_PREFIX}/logout":
            self.send_response(303)
            self.send_header("Set-Cookie", self._build_cookie_header("", 0))
            self.send_header("Location", f"{LOGIN_PREFIX}/login")
            self.end_headers()
            return

        if path != f"{LOGIN_PREFIX}/login":
            self.send_response(404)
            self.end_headers()
            return

        length = int(self.headers.get("Content-Length", "0"))
        if length > 8192:
            self.send_response(413)
            self.end_headers()
            return

        raw_body = self.rfile.read(length).decode("utf-8", errors="replace")
        form = parse_qs(raw_body)
        username = form.get("username", [""])[0]
        password = form.get("password", [""])[0]
        next_url = safe_next_url(form.get("next", ["/"])[0])

        ip = self._client_ip()
        if self._is_rate_limited(ip):
            body = render_login_page(
                next_url, "Te veel mislukte pogingen. Probeer het over enkele minuten opnieuw."
            )
            self.send_response(429)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        user_ok = hmac.compare_digest(username, AUTH_USERNAME)
        pass_ok = verify_password(password, AUTH_PASSWORD_HASH)

        if user_ok and pass_ok:
            self._clear_failures(ip)
            expires_at = int(time.time()) + SESSION_TTL_SECONDS
            token = sign_session(AUTH_USERNAME, expires_at)
            self.send_response(303)
            self.send_header(
                "Set-Cookie", self._build_cookie_header(token, SESSION_TTL_SECONDS)
            )
            self.send_header("Location", next_url)
            self.end_headers()
            return

        self._record_failure(ip)
        time.sleep(0.5)
        body = render_login_page(next_url, "Ongeldige gebruikersnaam of wachtwoord.")
        self.send_response(401)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    parser = argparse.ArgumentParser(description="Hermes Nginx auth_request server")
    parser.add_argument(
        "--hash-password",
        action="store_true",
        help="Generate a PBKDF2-SHA256 password hash and exit",
    )
    args = parser.parse_args()

    if args.hash_password:
        pw = os.environ.get("HERMES_RAW_PASSWORD")
        if not pw:
            pw = getpass.getpass("Wachtwoord: ")
        print(hash_password(pw))
        return

    if not AUTH_PASSWORD_HASH or not SESSION_SECRET:
        sys.stderr.write(
            "ERROR: AUTH_PASSWORD_HASH and SESSION_SECRET must be set.\n"
        )
        sys.exit(1)

    server = ThreadingHTTPServer((AUTH_HOST, AUTH_PORT), AuthHandler)
    sys.stderr.write(f"[hermes-auth] Listening on http://{AUTH_HOST}:{AUTH_PORT}\n")
    server.serve_forever()


if __name__ == "__main__":
    main()
