# Instalar el bot de facturas en el VPS

El bot hace invoices en PDF y Excel desde Telegram **sin usar IA**: no gasta saldo de nada. Solo necesita que el VPS esté prendido.

## 1. Crear el bot en Telegram
1. En Telegram, abre **@BotFather** y mándale `/newbot`.
2. Ponle un nombre (por ejemplo "Facturas") y un usuario que termine en `bot`.
3. Copia el **token** que te da (algo como `123456789:AAE...`). No lo compartas.

Usa un bot **nuevo**, no el de Hermes.

## 2. Abrir la terminal del VPS
En el panel de tu proveedor del VPS, busca **"Terminal"**, **"Consola"** o **"Browser terminal"**. O desde Windows, en PowerShell: `ssh root@IP-DEL-VPS`.

## 3. Pegar el instalador
Primero crea `/opt/facturas/clientes.json` con los datos de tus clientes (mira `clientes.example.json`). Luego pega esto (cambia los números por el último invoice de cada cliente):
```bash
curl -fsSL https://raw.githubusercontent.com/Nicaragua2018/Nicaragua2018/main/facturas/instalar.sh -o instalar.sh && NUMEROS="cliente1=29 cliente2=31" bash instalar.sh
```
El instalador baja el bot, instala lo necesario, te pide el token y deja el bot corriendo siempre: se reinicia solo si se cae y arranca solo al prender el VPS.

## 4. Autorizar
1. Escríbele `/start` a tu bot: **la primera persona que le escribe queda como administrador** (recibe copia de cada invoice y los avisos de error).
2. Cuando otra persona le escriba, al administrador le llega un botón **✅ Autorizar**.

## Si algo falla
```bash
journalctl -u facturas-bot -n 50 --no-pager
```
Para actualizar el bot, vuelve a correr el mismo comando del paso 3: conserva los datos y los números.

---

## Opcional: skill para Hermes
`SKILL.md` es una versión para Hermes Agent (con IA). Hace lo mismo pero gasta saldo en cada mensaje. Para usarla, copia la carpeta a `~/.hermes/skills/facturas-construccion/` y corrige las rutas dentro del SKILL.md.
