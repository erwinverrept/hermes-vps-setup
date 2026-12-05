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
