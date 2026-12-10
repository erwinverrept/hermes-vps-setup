# Jarvisio / Hermes Agent VPS Setup — Complete Project Dossier

Dit document bevat de volledige architectuur, configuratie, probleemoplossing en broncode van het project **hermes-vps-setup** voor het veilig draaien van de NousResearch Hermes Agent webinterface achter een apart inlogscherm en HTTPS op een Ubuntu VPS.

---

## 1. Architectuur & Verkeersstroom

```text
Browser (https://jarvisio.ddns.net/)
   │
   ▼  (HTTPS :443, Let's Encrypt TLS)
moto_caddy (Docker caddy:2-alpine)
   │  reverse_proxy 172.18.0.1:8181
   ▼
Nginx (host, poort 8181)
   ├── absolute_redirect off (behoudt https:// bij redirects)
   ├── location ~* /\.hermes -> deny all (404)
   ├── location = /_auth/verify (internal auth_request) ──► 127.0.0.1:9000 (hermes-auth)
   ├── location /_auth/ (login & logout scherm)         ──► 127.0.0.1:9000 (hermes-auth)
   └── location / (als geauthenticeerd)
          proxy_set_header Host 127.0.0.1:9119
          WebSocket / SSE streaming ingeschakeld
          ──► 127.0.0.1:9119 (Hermes Dashboard)
```

---

## 2. Beveiliging & Belangrijke Instellingen

- **Apart inlogscherm (`auth_server.py`):**
  - Zelfstandige Python 3-server (alleen standaardbibliotheek) op `127.0.0.1:9000` als systemd-service (`hermes-auth`).
  - Wachtwoorden worden gehasht met **PBKDF2-SHA256** (260.000 iteraties, 16-byte random salt) en opgeslagen in `/etc/hermes-auth/config.env` (`chmod 600`).
  - Sessiecookies (`hermes_session`) zijn HMAC-SHA256 ondertekend, `HttpOnly`, `SameSite=Lax`, en met `COOKIE_SECURE=true` alleen geldig over HTTPS.
  - Brute-force bescherming: max 5 mislukte pogingen per IP binnen 300 seconden (`429 Too Many Requests`).
- **Nginx reverse proxy:**
  - `absolute_redirect off;` zorgt dat 302-redirects naar `/_auth/login` relatief blijven zodat Caddy HTTPS behouden blijft.
  - `proxy_set_header Host 127.0.0.1:9119;` voorkomt dat Hermes Dashboard verzoeken weigert wegens Host-headervalidatie.
  - Blokkering van `/.hermes` voorkomt blootstelling van configuratie en sleutels.
- **Firewall (Oracle Cloud + Ubuntu `iptables`):**
  - Oracle Cloud VCN Ingress Rules: TCP `80`, `443` (en optioneel `8181` tijdens direct testen).
  - Ubuntu `iptables`: poort `8181` moet vóór de standaard `REJECT ... icmp-host-prohibited` regel staan zodat ook Caddy (`172.18.0.1`) Nginx kan bereiken.

---

## 3. Opgeloste Aandachtspunten & Beheer

- **Poortconflicten:** Poort `80` en `443` waren bezet door `moto_caddy` (Docker) en `8080` door een andere service; daarom draait Nginx op poort `8181` achter Caddy.
- **Caddy reload:** Na aanpassing van `/home/ubuntu/moto-logistiek/Caddyfile` (bind-mount) was `sudo docker restart moto_caddy` nodig om de nieuwe `jarvisio.ddns.net`-configuratie en het Let's Encrypt-certificaat te laden.
- **Hermes Dashboard vs. Web-app migratie:** Het dashboard op `127.0.0.1:9119` toont *Sessies, Analyse, Logboeken, Cron, Vaardigheden, Configuratie, Sleutels, Systeem*. Eventueel verhuizen naar de nieuwe Web-app kan teruggedraaid worden met `hermes -p default gateway migrate --backends --restore`.
- **Gemini koppelen:** Een consumenten-abonnement (Gemini AI Pro) geeft geen API-toegang voor Hermes. Gebruik een API-key uit Google AI Studio (`GEMINI_API_KEY`) of Google Cloud Vertex AI.
- **Handige commando's op de VPS:**
  - Uitloggen: `https://jarvisio.ddns.net/_auth/logout`
  - Auth logs: `sudo journalctl -u hermes-auth -f`
  - Wachtwoord wijzigen: `python3 /opt/hermes-auth/auth_server.py --hash-password` -> plakken in `/etc/hermes-auth/config.env` -> `sudo systemctl restart hermes-auth`

---

## 4. Bronbestanden


### `README.md`

```markdown
# Hermes Webinterface achter een apart inlogscherm (VPS Setup)

Deze map bevat een lichtgewicht Nginx-configuratie en installatiescript waarmee je **NousResearch Hermes Agent** (standaard op `127.0.0.1:9119`, of `8787` bij `hermes-webui`) veilig op een Ubuntu/Debian VPS kunt draaien achter een apart HTML-inlogscherm.

## Hoe het werkt

1. **Hermes Agent** blijft alleen lokaal luisteren op `127.0.0.1:9119` (niet direct op internet).
2. **Nginx** vangt al het publieke verkeer af op poort 80/443 en controleert via `auth_request` of je een geldige sessiecookie hebt.
3. Heb je nog geen sessie? Dan stuurt Nginx je door naar **`/_auth/login`** (het aparte inlogscherm, geserveerd door `auth_server.py` op `127.0.0.1:9000`).
4. Na inloggen krijg je een HMAC-ondertekende `HttpOnly` sessiecookie (24 uur geldig) en word je teruggestuurd naar de Hermes webinterface, inclusief volledige WebSocket- en streaming-ondersteuning.

## Bestanden

- [`install-vps.sh`](file:///home/antigravity/hermes-vps-setup/install-vps.sh) — Installatiescript voor Ubuntu/Debian (installeert Nginx, `hermes-auth` systemd-service en optioneel Let's Encrypt HTTPS).
- [`auth_server.py`](file:///home/antigravity/hermes-vps-setup/auth_server.py) — Zelfstandige Python 3 auth-server (geen extra `pip`-pakketten nodig) met PBKDF2-SHA256 wachtwoordhashing, brute-force rate limiting en apart inlogscherm.
- [`nginx-hermes.conf.template`](file:///home/antigravity/hermes-vps-setup/nginx-hermes.conf.template) — Nginx reverse proxy configuratie met `auth_request`, WebSocket-headers en blokkering van `/.hermes`.

## Installatie op je VPS

1. Kopieer deze map naar je VPS (bijvoorbeeld met `scp`):
   ```bash
   scp -r hermes-vps-setup gebruiker@jouw-vps-ip:~/
   ```
2. Voer op de VPS het installatiescript uit:
   ```bash
   cd ~/hermes-vps-setup
   sudo bash install-vps.sh
   ```
3. Zorg dat Hermes op de VPS lokaal draait:
   ```bash
   hermes dashboard --host 127.0.0.1 --port 9119 --no-open
   ```

## Handige commando's op de VPS

- **Uitloggen**: ga naar `https://jouw-domein/_auth/logout`
- **Wachtwoord wijzigen**: genereer een nieuwe hash met `python3 /opt/hermes-auth/auth_server.py --hash-password`, zet die in `/etc/hermes-auth/config.env` bij `AUTH_PASSWORD_HASH=`, en herstart met `sudo systemctl restart hermes-auth`.
- **Logs bekijken**: `sudo journalctl -u hermes-auth -f`
```


### `nginx-hermes.conf.template`

```nginx
map $http_upgrade $connection_upgrade {
    default upgrade;
    ''      close;
}

server {
    listen __NGINX_PORT__;
    listen [::]:__NGINX_PORT__;
    server_name __SERVER_NAME__;
    absolute_redirect off;

    # Beveiliging: nooit directe toegang tot .hermes-configuratie of secrets
    location ~* /\.hermes {
        deny all;
        return 404;
    }

    # Interne auth-check voor Nginx auth_request
    location = /_auth/verify {
        internal;
        proxy_pass http://127.0.0.1:__AUTH_PORT__/_auth/verify;
        proxy_pass_request_body off;
        proxy_set_header Content-Length "";
        proxy_set_header X-Original-URI $request_uri;
        proxy_set_header Cookie $http_cookie;
    }

    # Apart inlog- en uitlogscherm (publiek bereikbaar)
    location /_auth/ {
        proxy_pass http://127.0.0.1:__AUTH_PORT__/_auth/;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # Redirect naar het aparte inlogscherm bij 401
    location @login_redirect {
        return 302 /_auth/login?next=$request_uri;
    }

    # Beschermde Hermes webinterface
    location / {
        auth_request /_auth/verify;
        error_page 401 = @login_redirect;

        proxy_pass http://127.0.0.1:__HERMES_PORT__;
        proxy_http_version 1.1;

        proxy_set_header Host 127.0.0.1:__HERMES_PORT__;
        proxy_set_header X-Forwarded-Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # WebSocket & streaming (SSE) ondersteuning
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
        proxy_buffering off;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
    }
}
```


### `auth_server.py`

```python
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
```


### `install-vps.sh`

```bash
#!/usr/bin/env bash
set -euo pipefail

# Idempotent VPS install script voor Nginx + apart inlogscherm voor Hermes Agent
# Uitvoeren op Ubuntu/Debian VPS als root (of met sudo):
#   sudo bash install-vps.sh

if [[ "${EUID}" -ne 0 ]]; then
  echo "Fout: voer dit script uit als root (bijv. sudo bash $0)" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ ! -f "${SCRIPT_DIR}/auth_server.py" || ! -f "${SCRIPT_DIR}/nginx-hermes.conf.template" ]]; then
  echo "Fout: auth_server.py en nginx-hermes.conf.template moeten in ${SCRIPT_DIR} staan." >&2
  exit 1
fi

# Configuratie (via omgevingsvariabelen of interactieve invoer)
if [[ -z "${DOMAIN:-}" ]]; then
  read -r -p "Domeinnaam (laat leeg voor IP/HTTP zonder domein): " DOMAIN
fi
SERVER_NAME="${DOMAIN:-_}"

if [[ -z "${NGINX_PORT:-}" ]]; then
  read -r -p "Poort waarop Nginx moet luisteren [8080]: " NGINX_PORT
  NGINX_PORT="${NGINX_PORT:-8080}"
fi

if [[ -z "${HERMES_PORT:-}" ]]; then
  read -r -p "Lokale Hermes Web UI poort [9119 voor official dashboard, 8787 voor hermes-webui]: " HERMES_PORT
  HERMES_PORT="${HERMES_PORT:-9119}"
fi

AUTH_PORT="${AUTH_PORT:-9000}"

if [[ -z "${AUTH_USERNAME:-}" ]]; then
  read -r -p "Inlog-gebruikersnaam [admin]: " AUTH_USERNAME
  AUTH_USERNAME="${AUTH_USERNAME:-admin}"
fi

if [[ -z "${AUTH_PASSWORD:-}" ]]; then
  while true; do
    read -r -s -p "Inlog-wachtwoord: " AUTH_PASSWORD
    echo
    read -r -s -p "Herhaal wachtwoord: " AUTH_PASSWORD_CONFIRM
    echo
    if [[ -n "${AUTH_PASSWORD}" && "${AUTH_PASSWORD}" == "${AUTH_PASSWORD_CONFIRM}" ]]; then
      break
    fi
    echo "Wachtwoorden komen niet overeen of zijn leeg. Probeer opnieuw."
  done
fi

ENABLE_HTTPS="${ENABLE_HTTPS:-}"
if [[ "${NGINX_PORT}" != "80" ]]; then
  ENABLE_HTTPS="false"
elif [[ -n "${DOMAIN}" && -z "${ENABLE_HTTPS}" ]]; then
  read -r -p "HTTPS inschakelen via Let's Encrypt Certbot? (j/n) [j]: " HTTPS_ANS
  HTTPS_ANS="${HTTPS_ANS:-j}"
  if [[ "${HTTPS_ANS}" =~ ^[jJyY]$ ]]; then
    ENABLE_HTTPS="true"
  else
    ENABLE_HTTPS="false"
  fi
elif [[ -z "${DOMAIN}" ]]; then
  ENABLE_HTTPS="false"
fi

COOKIE_SECURE="false"
if [[ "${ENABLE_HTTPS}" == "true" ]]; then
  COOKIE_SECURE="true"
fi

echo "==> Pakketten installeren (nginx, python3)..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
PACKAGES=(nginx python3)
if [[ "${ENABLE_HTTPS}" == "true" ]]; then
  PACKAGES+=(certbot python3-certbot-nginx)
fi
apt-get install -y -qq "${PACKAGES[@]}"

echo "==> Hermes Auth-server installeren in /opt/hermes-auth..."
mkdir -p /opt/hermes-auth /etc/hermes-auth
install -m 0755 "${SCRIPT_DIR}/auth_server.py" /opt/hermes-auth/auth_server.py

PASSWORD_HASH="$(HERMES_RAW_PASSWORD="${AUTH_PASSWORD}" python3 /opt/hermes-auth/auth_server.py --hash-password)"
SESSION_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"

cat > /etc/hermes-auth/config.env <<EOF
AUTH_HOST=127.0.0.1
AUTH_PORT=${AUTH_PORT}
AUTH_USERNAME=${AUTH_USERNAME}
AUTH_PASSWORD_HASH=${PASSWORD_HASH}
SESSION_SECRET=${SESSION_SECRET}
SESSION_TTL_SECONDS=86400
COOKIE_NAME=hermes_session
COOKIE_SECURE=${COOKIE_SECURE}
LOGIN_PREFIX=/_auth
EOF
chmod 0600 /etc/hermes-auth/config.env

echo "==> Systemd service hermes-auth configureren..."
cat > /etc/systemd/system/hermes-auth.service <<EOF
[Unit]
Description=Hermes Login & Auth Request Server
After=network.target

[Service]
Type=simple
EnvironmentFile=/etc/hermes-auth/config.env
ExecStart=/usr/bin/python3 /opt/hermes-auth/auth_server.py
Restart=always
RestartSec=3
NoNewPrivileges=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now hermes-auth.service
systemctl restart hermes-auth.service

echo "==> Nginx reverse proxy configureren..."
sed \
  -e "s|__NGINX_PORT__|${NGINX_PORT}|g" \
  -e "s|__SERVER_NAME__|${SERVER_NAME}|g" \
  -e "s|__AUTH_PORT__|${AUTH_PORT}|g" \
  -e "s|__HERMES_PORT__|${HERMES_PORT}|g" \
  "${SCRIPT_DIR}/nginx-hermes.conf.template" > /etc/nginx/sites-available/hermes-proxy

ln -sfn /etc/nginx/sites-available/hermes-proxy /etc/nginx/sites-enabled/hermes-proxy
rm -f /etc/nginx/sites-enabled/default

nginx -t
systemctl enable --now nginx
systemctl reload nginx

if [[ "${ENABLE_HTTPS}" == "true" && -n "${DOMAIN}" ]]; then
  echo "==> Let's Encrypt certificaat aanvragen voor ${DOMAIN}..."
  if [[ -n "${CERTBOT_EMAIL:-}" ]]; then
    certbot --nginx -d "${DOMAIN}" --non-interactive --agree-tos -m "${CERTBOT_EMAIL}" --redirect
  else
    certbot --nginx -d "${DOMAIN}" --redirect
  fi
fi

PORT_SUFFIX=""
if [[ "${NGINX_PORT}" != "80" ]]; then
  PORT_SUFFIX=":${NGINX_PORT}"
fi

echo ""
echo "=========================================================="
echo " Klaar! Hermes Webinterface staat achter het inlogscherm."
echo "=========================================================="
if [[ "${ENABLE_HTTPS}" == "true" && -n "${DOMAIN}" ]]; then
  echo " URL:       https://${DOMAIN}/"
  echo " Uitloggen: https://${DOMAIN}/_auth/logout"
elif [[ -n "${DOMAIN}" ]]; then
  echo " URL:       http://${DOMAIN}${PORT_SUFFIX}/"
  echo " Uitloggen: http://${DOMAIN}${PORT_SUFFIX}/_auth/logout"
else
  echo " URL:       http://<JOUW-VPS-IP>${PORT_SUFFIX}/"
  echo " Uitloggen: http://<JOUW-VPS-IP>${PORT_SUFFIX}/_auth/logout"
fi
echo " Nginx:     poort ${NGINX_PORT}"
echo " Upstream:  http://127.0.0.1:${HERMES_PORT}"
echo " Auth log:  journalctl -u hermes-auth -f"
echo ""
echo " Zorg dat Hermes lokaal draait, bijvoorbeeld:"
echo "   hermes dashboard --host 127.0.0.1 --port ${HERMES_PORT} --no-open"
echo "=========================================================="
```

