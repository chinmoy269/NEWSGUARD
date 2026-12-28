#!/usr/bin/env bash
# Run in a disposable Linux CI runner only. No public listeners or live keys.
set -euo pipefail
export NEWSGUARD_PRODUCTION=1 NEWSGUARD_HOST=news.example.org NEWSGUARD_DISK_CACHE=0
export NEWSGUARD_SECRET="$(python -c 'import secrets; print(secrets.token_hex(32))')"
unset GNEWS_API_KEY NEWSDATA_API_KEY NEWSGUARD_HOME_RSS NEWSGUARD_GEMINI_KEY TAVILY_API_KEY NEWSGUARD_RSS
root="$(mktemp -d)"
trap 'kill "$proxy" "$backend" 2>/dev/null || true' EXIT
proxy="" backend=""
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=news.example.org \
    -addext subjectAltName=DNS:news.example.org -keyout "$root/ci.key" -out "$root/ci.crt"
gunicorn -b "unix:$root/app.sock" -w 4 --threads 8 wsgi:app &
backend=$!
for i in {1..50}; do if test -S "$root/app.sock"; then break; fi; sleep .1; done
{
    echo "worker_processes 2; pid $root/nginx.pid; error_log stderr; events { worker_connections 4096; } http {"
    echo "client_body_temp_path $root/body; proxy_temp_path $root/proxy; fastcgi_temp_path $root/fastcgi; uwsgi_temp_path $root/uwsgi; scgi_temp_path $root/scgi;"
    sed -e "s|/var/cache/nginx/newsguard|$root/cache|g" -e "s|/run/newsguard/app.sock|$root/app.sock|g" \
        -e "s|/etc/letsencrypt/live/news.example.org/fullchain.pem|$root/ci.crt|g" \
        -e "s|/etc/letsencrypt/live/news.example.org/privkey.pem|$root/ci.key|g" \
        -e "s|/var/log/nginx/newsguard-error.log|stderr|g" \
        -e 's/listen 80;/listen 127.0.0.1:8080;/' -e 's/listen 443 ssl;/listen 127.0.0.1:8443 ssl;/' deploy/nginx.conf
    echo '}'
} > "$root/nginx.conf"
ulimit -n 8192
nginx -e stderr -t -p "$root" -c "$root/nginx.conf"
nginx -e stderr -p "$root" -c "$root/nginx.conf" -g 'daemon off;' &
proxy=$!
sleep 2
(cd "$root" && python "$OLDPWD/deploy/https_smoke.py")
