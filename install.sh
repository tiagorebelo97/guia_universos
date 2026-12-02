#!/bin/bash
# Guia de Universos — build e (re)instalação no Unraid.
# Uso: bash install.sh            (IP por defeito 192.168.0.22)
#      IP=192.168.0.23 bash install.sh
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
NAME=guia-universos
IP="${IP:-192.168.0.22}"
DATA=/mnt/user/appdata/guia-universos/data
mkdir -p "$DATA"

find_c(){ docker ps --format '{{.Names}}' | grep -i -m1 -x "$1" || docker ps --format '{{.Names}}' | grep -i -m1 "$1" || true; }
RADARR=$(find_c radarr); SONARR=$(find_c sonarr); SEERR=$(find_c seerr); SCROB=$(find_c scrob)
echo "Contentores: radarr=$RADARR sonarr=$SONARR seerr=$SEERR scrob=$SCROB"

xml_key(){ [ -n "$1" ] && docker exec "$1" cat /config/config.xml 2>/dev/null | sed -n 's:.*<ApiKey>\(.*\)</ApiKey>.*:\1:p' | head -1 || true; }
RADARR_KEY=$(xml_key "$RADARR"); SONARR_KEY=$(xml_key "$SONARR")
SEERR_KEY=$( [ -n "$SEERR" ] && docker exec "$SEERR" cat /app/config/settings.json 2>/dev/null | grep -o '"apiKey": *"[^"]*"' | head -1 | sed 's/.*"\([^"]*\)"$/\1/' || true)
SCROB_KEY=$( [ -n "$SCROB" ] && docker exec "$SCROB" psql -h 127.0.0.1 -U scrob scrob -tAc "select api_key from users order by id limit 1" 2>/dev/null | tr -d '[:space:]' || true)

ask(){ local v="$1"; if [ -z "${!v}" ]; then read -rsp "$v não encontrada, cola-a aqui: " "$v"; echo; fi; }
ask SCROB_KEY; ask SEERR_KEY; ask RADARR_KEY; ask SONARR_KEY
echo "Chaves: scrob=${#SCROB_KEY} seerr=${#SEERR_KEY} radarr=${#RADARR_KEY} sonarr=${#SONARR_KEY} caracteres"

echo "A construir a imagem…"
docker build -q -t guia-universos:latest "$SRC" >/dev/null

docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --name "$NAME" --network br0 --ip "$IP" --restart unless-stopped \
  -e TZ=Europe/Lisbon \
  -e SCROB_URL=http://192.168.0.11:7330/api/proxy -e SCROB_API_KEY="$SCROB_KEY" \
  -e SEERR_URL=http://192.168.0.5:5055 -e SEERR_API_KEY="$SEERR_KEY" \
  -e RADARR_URL=http://192.168.0.7:7878 -e RADARR_API_KEY="$RADARR_KEY" \
  -e SONARR_URL=http://192.168.0.9:8989 -e SONARR_API_KEY="$SONARR_KEY" \
  -e MAINTAINERR_URL=http://192.168.0.21:6246 \
  -e GB_PER_HOUR=6 -e ABANDON_DAYS=60 \
  -v "$DATA":/data \
  -l net.unraid.docker.managed=dockerman \
  -l net.unraid.docker.webui="http://$IP:8080/" \
  -l net.unraid.docker.icon="https://raw.githubusercontent.com/walkxcode/dashboard-icons/main/png/plex.png" \
  guia-universos:latest >/dev/null

docker image prune -f >/dev/null
echo "Pronto: http://$IP:8080  (a primeira carga demora 1-3 min a ler o Seerr)"
