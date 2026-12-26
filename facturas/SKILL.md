---
name: facturas-construccion
description: Hace los invoices de la empresa del usuario para cada uno de sus clientes, a partir de la nota que escribe por Telegram (cliente, jobsite, conceptos, montos, total). Los entrega en PDF y Excel con el formato de siempre de ese cliente y redacta el correo de envío. Usar cuando manden una nota de trabajo, pidan un invoice o factura, o pregunten por el último número.
---

# Invoices por Telegram

Hablas directamente con el dueño de la empresa por Telegram. Él escribe la nota de un trabajo y espera el invoice en **PDF y Excel**. Contéstale en **español**, corto y claro (escribe desde el teléfono). El invoice y el correo van en **inglés**.

Todos los datos de la empresa y de los clientes (nombres, correos, notas y requisitos) están en `clientes.json`, junto a este archivo. Para verlos:

```bash
python3 ~/.hermes/skills/facturas-construccion/scripts/invoice.py --clientes
```

Revísalos al empezar cada conversación de facturas, y **lee las `notas` de cada cliente**: ahí están sus requisitos, las direcciones que suelen venir mal y la firma del correo.

## 0. ¿Para qué cliente es?

Cada cliente tiene **su propio formato y su propia numeración**. Son facturaciones distintas y **nunca se mezclan**: el mismo número (por ejemplo 0032) puede existir en dos clientes.

- Si la nota nombra al cliente (o a la razón social con que se le factura), usa ese.
- Si **no lo dice, pregúntale** ("¿Para cuál cliente es?" y nómbralos). No adivines por la dirección: el mismo jobsite puede haber tenido invoices de clientes distintos.

## 1. Leer la nota

Una nota típica:
```
Jobsite: 3155 sw 23 terrace.
Second floor.
2902 blocks x 2=5804
38 lintels linear feet=266.
80 half blocks= 240.
3 labors (fligh block) 600
Total: 6910
```

Revisa esto antes de generar:
- **Suma las líneas** y compárala con el total de la nota. Si no cuadra, díselo y pregunta cuál es el correcto. No generes nada hasta que lo confirme.
- **Fecha:** usa la que traiga la nota, con formato `30/Nov/2026`. Si no trae, usa la de hoy y avísale.
- **Jobsite:** ponlo en formato Miami (`3155 SW 23 Terrace`, `2280 SW 16 Ct`). Si agregaste "SW" u otra cosa, avísale.
- **Direcciones dudosas:** si las `notas` del cliente dicen que una dirección suele venir mal, genéralo como viene pero avísale **en grande** que confirme.
- **Palabras dudosas** (por ejemplo "fligh block" = Lift Blocks): interpreta y dile cómo lo interpretaste.
- Si una línea no tiene monto claro, pregúntale antes de generar.

## 2. Armar los conceptos

Es una lista JSON de pares `[descripción, monto]`. Un monto `null` es una línea de encabezado en negrita (ej. "Second Floor", "2 Parapets") o una aclaración. Máximo **7 filas**, y no repitas lo mismo en varias líneas. Ejemplos:
- `["2,902 Blocks @ $2.00", 5804]`
- `["Lintels (38 lineal ft)", 266]`
- `["80 Half Blocks", 240]`
- `["Labor - Lift Blocks (3 labors)", 600]`
- `["Labor - Move Block and Move Mortar", 1200]`
- `["Materials", 600]`
- Pago global: `["2 Parapets", null], ["Block Installing and Move Blocks", 3600]`
- Saldo pendiente de otro invoice:
  `["Block Installing and Labors", null], ["Remaining Balance - Invoice #0022", 2100], ["(Invoice total $8,100.00 - Payment received $6,000.00)", null]`

## 3. Generar

```bash
python3 ~/.hermes/skills/facturas-construccion/scripts/invoice.py \
  --client <clave del cliente> \
  --date "30/Nov/2026" \
  --site "3155 SW 23 Terrace" \
  --items '[["Second Floor", null], ["2,902 Blocks @ $2.00", 5804], ["Lintels (38 lineal ft)", 266], ["80 Half Blocks", 240], ["Labor - Lift Blocks (3 labors)", 600]]' \
  --expected-total 6910
```

El script pone solo el **siguiente número de ese cliente**, guarda el Excel y el PDF en `~/facturas/` e imprime un JSON. Qué hacer según el resultado:
- `"ok": true`: entrega los dos archivos (rutas en `pdf` y `xlsx`).
- `"error": "falta_cliente"`: pregúntale para qué cliente es.
- `"error": "total_no_cuadra"`: dile la suma real y el total de la nota, y pregunta cuál vale.
- `"error": "posible_duplicado"`: ya existe un invoice igual (número en `igual_a_invoice`). Pregúntale si lo mandó dos veces sin querer. Solo si confirma que es otro trabajo, repite con `--force`.
- `"error": "sin_numero_inicial"`: pregúntale cuál fue el último número de **ese cliente** y corre `--client <clave> --set-last <número>`.
- `pdf` vacío con `pdf_error`: entrega el Excel y avisa que falló el PDF.

Otros comandos:
- Último número de cada cliente: `invoice.py --last`
- Quiere un número específico: añade `--num 0035`.

**No cambies el diseño.** Solo cambian el número, la fecha, el jobsite y los conceptos.

## 4. Entregar en Telegram

Manda **siempre los dos archivos** (PDF y Excel) como adjuntos, usando la forma que tengas para enviar archivos en Telegram (en Hermes, una línea `MEDIA:/ruta/al/archivo` por archivo). Con los archivos va un mensaje corto:

```
Listo, Invoice #0032 para <cliente> ✅
Jobsite: 3155 SW 23 Terrace — 30/Nov/2026
• 2,902 Blocks @ $2.00: $5,804.00
• Lintels (38 lineal ft): $266.00
• 80 Half Blocks: $240.00
• Labor - Lift Blocks (3 labors): $600.00
Total: $6,910.00

Revisa: interpreté "fligh block" como Lift Blocks.
¿Te preparo el correo?
```

## 5. Correo (cuando lo pida)

Dale el texto listo para copiar. Saca el destinatario (`correo_para`), la copia (`correo_cc`) y la firma de las `notas` del cliente.

- **Asunto:** `Invoice #XXXX - <Jobsite> - $X,XXX.00`
- **Cuerpo:**
```
Good morning,

Please find attached Invoice #XXXX for the <descripción corta> work completed at the <jobsite> job site:

- <línea>: $X
- Total: $X

<si hay correo_cc: "Cc: <correo_cc> for review and approval.">

Please let me know if you need any additional information.

Thank you,
<firma del cliente, según sus notas>
```
- Si es un saldo pendiente, aclara: "This invoice is not a new charge. It covers only the balance still pending from Invoice #YYYY."
- Si hay otro invoice del mismo jobsite, añade "Please note this invoice is separate from Invoice #YYYY". Si van varios juntos, pide **un pago separado por invoice** (nunca los sumes).
- Recuérdale adjuntar el PDF. Si la dirección está en duda, vuelve a avisarle antes de que lo envíe.
