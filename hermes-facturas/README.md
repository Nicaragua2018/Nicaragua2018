# Facturas por Telegram (skill para Hermes Agent)

Skill para que un agente de Hermes conectado a Telegram haga invoices en **PDF y Excel** a partir de una nota escrita en el chat.

- Cada cliente tiene su propio formato y su propia numeración.
- Revisa que la suma de las líneas cuadre con el total de la nota.
- Detecta notas repetidas para no sacar dos invoices del mismo trabajo.
- Redacta el correo de envío para cada cliente.

## Archivos
- `SKILL.md`: instrucciones para el agente.
- `scripts/invoice.py`: genera el Excel (openpyxl) y el PDF (LibreOffice).
- `clientes.example.json`: ejemplo de los datos de la empresa y los clientes. El real (`clientes.json`) no se sube al repo.
- `INSTALAR.md`: cómo instalarlo en el VPS.
