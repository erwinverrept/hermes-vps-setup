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
