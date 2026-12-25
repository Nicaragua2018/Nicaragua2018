# Instalar la skill de invoices en Hermes (VPS)

La skill hace invoices en PDF y Excel desde Telegram. Cada cliente tiene su propio formato y su propia numeración.

## 1. Subir la carpeta al VPS
Desde tu computadora (cambia `usuario@IP-DEL-VPS`):
```bash
scp facturas-construccion.zip usuario@IP-DEL-VPS:~
```

## 2. En el VPS: instalar dependencias
```bash
sudo apt update && sudo apt install -y unzip python3-openpyxl libreoffice-calc
```
(Si Hermes corre en su propio entorno de Python, instala `openpyxl` ahí con `pip install openpyxl`.)

## 3. Poner la skill en la carpeta de skills de Hermes
```bash
mkdir -p ~/.hermes/skills && unzip -o ~/facturas-construccion.zip -d ~/.hermes/skills/
```
Debe quedar así:
```
~/.hermes/skills/facturas-construccion/SKILL.md
~/.hermes/skills/facturas-construccion/clientes.json
~/.hermes/skills/facturas-construccion/scripts/invoice.py
```
Si tu Hermes usa otra carpeta de skills, ponla ahí y corrige las rutas en el SKILL.md.

## 4. Datos de los clientes
`clientes.json` tiene los datos de la empresa y de cada cliente. Si instalas desde el repo y no desde el zip, copia `clientes.example.json` como `clientes.json` y llénalo. **No subas `clientes.json` a GitHub.**

## 5. Último número de cada cliente
Cada cliente lleva su propio contador. Dile al script cuál fue el último de cada uno (cambia las claves y los números por los tuyos):
```bash
python3 ~/.hermes/skills/facturas-construccion/scripts/invoice.py --client cliente1 --set-last 29
```
```bash
python3 ~/.hermes/skills/facturas-construccion/scripts/invoice.py --client cliente2 --set-last 31
```
Para revisar: `invoice.py --clientes` muestra el último y el próximo número de cada cliente.

## 6. Probar desde el VPS
```bash
python3 ~/.hermes/skills/facturas-construccion/scripts/invoice.py --client cliente1 --num 9999 --date 01/Dec/2026 --site "TEST" --items '[["Test", 1]]'
```
Debe imprimir `"ok": true` y crear el PDF en `~/facturas/`. Luego bórralo y vuelve a fijar el número de ese cliente:
```bash
rm ~/facturas/INVOICE_9999_* && python3 ~/.hermes/skills/facturas-construccion/scripts/invoice.py --client cliente1 --set-last 29
```

## 7. Reiniciar Hermes
```bash
sudo systemctl restart hermes
```
(o `pm2 restart` / `docker restart`, según cómo lo tengas)

## 8. Probar en Telegram
Escríbele al bot una nota como las de siempre, diciendo el cliente. Debe contestar con el PDF y el Excel.

## Recomendado
- Limita el bot para que solo respondan los usuarios de Telegram autorizados (en la configuración de Telegram de Hermes).
- Para esta tarea alcanza con un modelo como Claude Sonnet; no hace falta Opus.
