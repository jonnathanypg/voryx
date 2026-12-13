#!/usr/bin/env bash
set -euo pipefail

# Run on Contabo VPS: /root/voryx/deploy/deploy-vps.sh
cd /root/voryx
git pull origin main

cd backend
if [ ! -d "venv" ]; then
  python3 -m venv venv
fi
source venv/bin/activate
pip install -q -r requirements.txt

cd /root/voryx
pm2 startOrReload ecosystem.config.js --update-env
pm2 save
echo "[Voryx] Backend deployed & running on 127.0.0.1:5020"
