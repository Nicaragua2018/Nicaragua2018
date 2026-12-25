# Instalar el bot de facturas en el VPS

El bot hace invoices en PDF y Excel desde Telegram **sin usar IA**: no gasta saldo de OpenRouter ni de nada. Solo necesita que el VPS esté prendido.

## 1. Crear el bot en Telegram
1. En Telegram, abre **@BotFather** y manda `/newbot`.
2. Ponle un nombre (por ejemplo "Facturas") y un usuario que termine en `bot`.
3. BotFather te da un **token** (algo como `123456789:AAE...`). Guárdalo: es la llave del bot, no lo compartas.

Usa un bot **nuevo**, no el de Hermes: si dos programas leen el mismo token, se pelean los mensajes.

## 2. Subir los archivos al VPS
Desde tu computadora (cambia `usuario@IP-DEL-VPS`):
```bash
scp facturas.zip usuario@IP-DEL-VPS:~
```

## 3. En el VPS: instalar
```bash
sudo apt update && sudo apt install -y unzip python3-openpyxl libreoffice-calc
```
```bash
sudo unzip -o ~/facturas.zip -d /opt/ && sudo chown -R $USER /opt/facturas
```
Debe quedar `/opt/facturas/bot/facturas_bot.py`, `/opt/facturas/scripts/invoice.py` y `/opt/facturas/clientes.json`.
(Si instalas desde el repo en vez del zip: copia `clientes.example.json` como `clientes.json` y llénalo.)

## 4. Último número de cada cliente
Cada cliente lleva su propio contador. Cambia las claves y los números por los tuyos (`--clientes` te muestra las claves):
```bash
python3 /opt/facturas/scripts/invoice.py --clientes
```
```bash
python3 /opt/facturas/scripts/invoice.py --client cliente1 --set-last 29
```
```bash
python3 /opt/facturas/scripts/invoice.py --client cliente2 --set-last 31
```

## 5. Configurar el token y los usuarios
```bash
sudo cp /opt/facturas/bot/facturas-bot.env.example /etc/facturas-bot.env && sudo chmod 600 /etc/facturas-bot.env && sudo nano /etc/facturas-bot.env
```
Pega el token. Para saber los IDs, deja `ALLOWED_USER_IDS` vacío por ahora, arranca el bot (paso 6) y escríbele `/id` desde cada teléfono. Luego pon los IDs separados por coma y reinicia el bot.

## 6. Dejarlo corriendo siempre
```bash
sed "s/CAMBIAR_USUARIO/$USER/" /opt/facturas/bot/facturas-bot.service | sudo tee /etc/systemd/system/facturas-bot.service >/dev/null
```
```bash
sudo systemctl daemon-reload && sudo systemctl enable --now facturas-bot
```
Revisar que esté corriendo:
```bash
systemctl status facturas-bot --no-pager
```
Ver lo que está haciendo:
```bash
journalctl -u facturas-bot -n 50 --no-pager
```
Después de cambiar `/etc/facturas-bot.env` o `clientes.json`: `sudo systemctl restart facturas-bot`.

Se reinicia solo si se cae y arranca solo cuando se prende el VPS.

## 7. Probar
Escríbele al bot `/ayuda` y luego una nota de prueba. Los invoices quedan guardados en `~/facturas/` del usuario que corre el bot.

---

## Opcional: skill para Hermes
`SKILL.md` es una versión para Hermes Agent (con IA). Hace lo mismo pero gasta saldo de OpenRouter en cada mensaje. Si quieres usarla, copia la carpeta a `~/.hermes/skills/facturas-construccion/` y corrige las rutas dentro del SKILL.md.
