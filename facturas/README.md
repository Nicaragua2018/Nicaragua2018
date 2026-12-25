# Facturas por Telegram

Herramientas para hacer invoices en **PDF y Excel** escribiendo una nota en Telegram.

- **`bot/`**: bot de Telegram **sin IA** (la opción recomendada). Lee la nota, pide el cliente con botones, muestra un resumen para confirmar y devuelve el PDF y el Excel. No gasta saldo de ningún servicio de IA.
- **`scripts/invoice.py`**: genera el invoice (Excel con openpyxl, PDF con LibreOffice). Cada cliente tiene su propio formato y su propia numeración.
- **`SKILL.md`**: la misma tarea como skill para Hermes Agent (con IA, opcional).
- **`clientes.example.json`**: ejemplo de los datos de la empresa y los clientes. El real (`clientes.json`) no se sube al repo.

## Qué revisa el bot
- Que las líneas sumen lo mismo que el `Total` de la nota, y que cuentas como `2902 blocks x 2 = 5804` estén bien.
- Direcciones que suelen venir mal (configurables por cliente).
- Notas repetidas, para no sacar dos invoices del mismo trabajo.
- Que solo lo usen los usuarios de Telegram autorizados.

## Pruebas
```bash
python3 -m unittest facturas/bot/test_bot.py -v
```

Instalación: ver `INSTALAR.md`.
