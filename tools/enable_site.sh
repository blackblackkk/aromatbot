#!/usr/bin/env bash
# Run as root on the existing Ubuntu/Nginx host, from the admin-catalog checkout.
set -euo pipefail
cd "$(dirname "$0")/.."
host=api.aromatno.shop
ip=72.56.67.114
[[ $EUID == 0 ]] || { echo 'Запустите через sudo.'; exit 1; }
[[ $(git branch --show-current) == admin-catalog ]] || { echo 'Нужна ветка admin-catalog.'; exit 1; }
systemctl is-active --quiet aromatbot || { echo 'Проверьте службу aromatbot.'; exit 1; }
work=$(systemctl show aromatbot -p WorkingDirectory --value)
case "$(realpath "$work")/" in "$PWD/"*) ;; *) echo "Служба работает из другой папки: $work"; exit 1;; esac
nginx -t
if ! getent ahostsv4 "$host" | awk '{print $1}' | grep -Fx "$ip" >/dev/null; then
  echo "DNS пока не указывает на $ip. Проверьте запись api в зоне aromatno.shop у REG.RU и повторите команду."
  exit 1
fi
if ! command -v certbot >/dev/null || ! certbot plugins 2>/dev/null | grep -q nginx; then
  apt-get update
  apt-get install -y certbot python3-certbot-nginx
fi
conf=/etc/nginx/conf.d/aromatno-shop-api.conf
if [[ ! -e $conf ]]; then
  if nginx -T 2>/dev/null | grep -E 'server_name.*api[.]aromatno[.]shop([ ;]|$)' >/dev/null; then
    echo 'Для api.aromatno.shop уже есть настройки Nginx. Проверьте их перед продолжением.'
    exit 1
  fi
  cat >"$conf" <<'NGINX'
# aromatno website API
limit_req_zone $binary_remote_addr zone=aromo_site:10m rate=8r/s;
server {
    listen 80;
    server_name api.aromatno.shop;
    location /api/ {
        limit_req zone=aromo_site burst=40 nodelay;
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
    location / { return 404; }
}
NGINX
  if ! nginx -t; then mv "$conf" "$conf.disabled"; exit 1; fi
  systemctl reload nginx
fi
certbot --nginx --redirect --keep-until-expiring -d "$host"
nginx -t
systemctl reload nginx
curl -fsS --max-time 15 "https://$host/api/changes" -o /dev/null
python3 -m py_compile bot/website.py bot/api.py bot/main.py
[[ -f /etc/aromatno/admin-password ]] || python3 bot/site_password.py
systemctl restart aromatbot
for i in {1..20}; do
  if curl -fsS --max-time 4 "https://$host/api/site/status" 2>/dev/null | grep -q '"ready": true'; then
    echo 'Готово. Откройте https://aromatno.shop/admin/'
    exit 0
  fi
  sleep 2
done
echo 'Проверьте службу командой systemctl status aromatbot --no-pager'
exit 1
