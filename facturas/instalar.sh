#!/usr/bin/env bash
# Instala o actualiza el bot de facturas en un VPS con Ubuntu/Debian.
# Se puede correr varias veces: actualiza el código y conserva los datos.
#
# Uso (como root):
#   curl -fsSL <url de este archivo> -o instalar.sh && bash instalar.sh
#
# Variables opcionales:
#   NUMEROS="cliente1=29 cliente2=31"   último número de cada cliente (solo si aún no hay uno)
#   RAMA=main                        rama de GitHub de donde bajar el código
set -euo pipefail

REPO="${REPO:-Nicaragua2018/Nicaragua2018}"
RAMA="${RAMA:-main}"
BASE_URL="${BASE_URL:-https://raw.githubusercontent.com/$REPO/$RAMA/facturas}"
DEST="${DEST:-/opt/facturas}"
ENV_FILE="${ENV_FILE:-/etc/facturas-bot.env}"
SKIP_APT="${SKIP_APT:-}"
SKIP_SYSTEMD="${SKIP_SYSTEMD:-}"

paso() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m✔ %s\033[0m\n' "$*"; }
fallo(){ printf '\n\033[1;31m✘ %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || [ -n "$SKIP_SYSTEMD" ] || fallo "Corre este instalador como root (escribe primero: sudo -i)"

if [ -z "$SKIP_APT" ]; then
  paso "1/5 Instalando programas (puede tardar unos minutos)…"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq python3 python3-openpyxl curl >/dev/null
  apt-get install -y -qq libreoffice-calc-nogui >/dev/null 2>&1 || apt-get install -y -qq libreoffice-calc >/dev/null
  ok "Programas instalados"
fi

paso "2/5 Bajando el bot…"
mkdir -p "$DEST/bot" "$DEST/scripts"
for f in bot/facturas_bot.py bot/facturas-bot.service scripts/invoice.py clientes.example.json; do
  curl -fsSL "$BASE_URL/$f" -o "$DEST/$f.nuevo" || fallo "No pude bajar $f de $BASE_URL"
  mv "$DEST/$f.nuevo" "$DEST/$f"
done
ok "Código en $DEST"

[ -f "$DEST/clientes.json" ] || fallo "Falta $DEST/clientes.json con los datos de tus clientes. Créalo (copia clientes.example.json) y vuelve a correr el instalador."
python3 -c "import json,sys; json.load(open(sys.argv[1]))" "$DEST/clientes.json" || fallo "$DEST/clientes.json tiene un error de formato"
ok "Datos de clientes encontrados"

paso "3/5 Números de invoice…"
for par in ${NUMEROS:-}; do
  cliente="${par%%=*}"; numero="${par#*=}"
  actual=$(python3 "$DEST/scripts/invoice.py" --clientes | python3 -c "import json,sys; print(json.load(sys.stdin)['clientes'].get('$cliente',{}).get('ultimo') or '')")
  if [ -z "$actual" ]; then
    python3 "$DEST/scripts/invoice.py" --client "$cliente" --set-last "$numero" >/dev/null
    ok "$cliente: último $numero"
  else
    ok "$cliente: ya tenía el último en $actual (no lo cambio)"
  fi
done
python3 "$DEST/scripts/invoice.py" --clientes | python3 -c "
import json,sys
for k,v in json.load(sys.stdin)['clientes'].items(): print(f'   {v[\"nombre\"]}: próximo invoice {v[\"proximo\"] or \"(sin número inicial)\"}')"

paso "4/5 Token del bot de Telegram…"
TOKEN=""
[ -f "$ENV_FILE" ] && TOKEN=$(sed -n 's/^TELEGRAM_TOKEN=//p' "$ENV_FILE" | head -1)
if ! [[ "$TOKEN" =~ ^[0-9]+:[A-Za-z0-9_-]{30,}$ ]]; then
  while true; do
    read -rp "Pega aquí el token que te dio BotFather y presiona Enter: " TOKEN </dev/tty
    TOKEN="$(echo "$TOKEN" | tr -d '[:space:]')"
    [[ "$TOKEN" =~ ^[0-9]+:[A-Za-z0-9_-]{30,}$ ]] && break
    echo "Ese token no tiene la forma correcta (números, dos puntos y letras). Inténtalo otra vez."
  done
fi
if [ -n "${SKIP_GETME:-}" ]; then BOTNAME=prueba_bot; else
BOTNAME=$(curl -fsS "https://api.telegram.org/bot$TOKEN/getMe" 2>/dev/null | python3 -c "import json,sys; print(json.load(sys.stdin)['result']['username'])" 2>/dev/null || true)
fi
[ -n "$BOTNAME" ] || fallo "Telegram no aceptó ese token. Revisa que lo copiaste completo y vuelve a correr el instalador."
ok "Token válido: @$BOTNAME"
umask 077
if [ -f "$ENV_FILE" ]; then
  sed -i "s|^TELEGRAM_TOKEN=.*|TELEGRAM_TOKEN=$TOKEN|" "$ENV_FILE"
else
  printf 'TELEGRAM_TOKEN=%s\nBOT_TZ=America/New_York\n' "$TOKEN" > "$ENV_FILE"
fi
umask 022

if [ -z "$SKIP_SYSTEMD" ]; then
  paso "5/5 Dejando el bot corriendo siempre…"
  sed -e "s/CAMBIAR_USUARIO/root/" -e "s|/opt/facturas|$DEST|g" "$DEST/bot/facturas-bot.service" > /etc/systemd/system/facturas-bot.service
  systemctl daemon-reload
  systemctl enable facturas-bot >/dev/null 2>&1
  systemctl restart facturas-bot
  sleep 4
  systemctl is-active --quiet facturas-bot || { journalctl -u facturas-bot -n 30 --no-pager; fallo "El bot no arrancó. Mándale a Claude lo que aparece arriba."; }
  ok "Bot corriendo"
fi

printf '\n\033[1;32m🎉 ¡Listo!\033[0m\n'
echo "1) En Telegram busca @$BOTNAME y escríbele /start  → tú quedas como administrador."
echo "2) Dile a la persona que hará los invoices que busque @$BOTNAME y le escriba /start  → te llega un botón para autorizarla."
