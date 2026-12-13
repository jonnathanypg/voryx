#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/root/voryx"
REPO_URL="https://github.com/jonnathanypg/voryx.git"
DOMAIN="api-voryx.weblifetech.com"

# 1. First-time clone or pull
if [ ! -d "$APP_DIR/.git" ]; then
  echo "[Voryx] First-time setup: cloning repository into $APP_DIR..."
  git clone "$REPO_URL" "$APP_DIR"
else
  echo "[Voryx] Updating existing repository..."
  cd "$APP_DIR"
  git fetch origin main
  git reset --hard origin/main
fi

cd "$APP_DIR"

# 2. First-time .env bootstrap (never overwrites existing .env)
if [ ! -f "$APP_DIR/backend/.env" ]; then
  echo "[Voryx] Creating initial backend/.env..."
  cp "$APP_DIR/backend/.env.production.example" "$APP_DIR/backend/.env"
  if [ -n "${NEON_DATABASE_URL:-}" ]; then
    sed -i "s|^DATABASE_URL=.*|DATABASE_URL=${NEON_DATABASE_URL}|" "$APP_DIR/backend/.env"
  fi
  if [ -n "${SMTP_PASSWORD:-}" ]; then
    sed -i "s|^SMTP_PASSWORD=.*|SMTP_PASSWORD=${SMTP_PASSWORD}|" "$APP_DIR/backend/.env"
  fi
  RAND_JWT=$(openssl rand -hex 32)
  sed -i "s|^JWT_SECRET_KEY=.*|JWT_SECRET_KEY=${RAND_JWT}|" "$APP_DIR/backend/.env"
fi

# 3. Python venv & dependencies
cd "$APP_DIR/backend"
if [ ! -d "venv" ]; then
  python3 -m venv venv
fi
source venv/bin/activate
pip install -q -r requirements.txt

# 4. PM2 start or reload
cd "$APP_DIR"
pm2 startOrReload ecosystem.config.js --update-env
pm2 save

# 5. First-time Nginx + SSL (idempotent — skipped on subsequent deploys)
NGINX_AVAIL="/etc/nginx/sites-available/$DOMAIN"
NGINX_ENABLED="/etc/nginx/sites-enabled/$DOMAIN"
if [ ! -f "$NGINX_AVAIL" ]; then
  echo "[Voryx] Configuring Nginx for $DOMAIN..."
  cp "$APP_DIR/deploy/nginx-voryx-api.conf" "$NGINX_AVAIL"
  ln -sf "$NGINX_AVAIL" "$NGINX_ENABLED"
  nginx -t && systemctl reload nginx
fi

if [ ! -d "/etc/letsencrypt/live/$DOMAIN" ] && command -v certbot >/dev/null 2>&1; then
  echo "[Voryx] Requesting SSL certificate for $DOMAIN (if DNS A record is ready)..."
  certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos -m voryx@weblifetech.com --redirect || \
    echo "[Voryx] Certbot skipped (make sure DNS A record for $DOMAIN points to this VPS IP)."
fi

echo "[Voryx] Deploy complete! Backend running on 127.0.0.1:5020"

