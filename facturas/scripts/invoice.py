#!/usr/bin/env python3
"""Genera invoices (Excel + PDF) para cada cliente configurado en clientes.json.

Cada cliente tiene su propio formato y su propia numeración.

Uso (el agente lo llama así):
  python3 invoice.py --client cliente1 --date 30/Nov/2026 --site "3155 SW 23 Terrace" \
      --items '[["Second Floor", null], ["2,902 Blocks @ $2.00", 5804], ["80 Half Blocks", 240]]' \
      --expected-total 6044

  python3 invoice.py --clientes                    # clientes, correos, notas y próximo número
  python3 invoice.py --last                        # último número de cada cliente
  python3 invoice.py --client cliente2 --set-last 31  # fija el último número de ese cliente

Opciones: --num 0030 (forzar número), --force (generar aunque parezca repetido).
Imprime un JSON con el resultado.

Datos de la empresa y de los clientes: clientes.json junto a la carpeta scripts/
(o la ruta en FACTURAS_CLIENTES). Ver clientes.example.json.
"""
import argparse, datetime, hashlib, json, os, shutil, subprocess, sys, tempfile

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.environ.get("FACTURAS_CLIENTES", os.path.join(HERE, "..", "clientes.json"))
OUT_DIR = os.environ.get("FACTURAS_DIR", os.path.join(os.path.expanduser("~"), "facturas"))
STATE = os.path.join(OUT_DIR, "estado.json")

NAVY = PatternFill("solid", fgColor="000080"); GREY = PatternFill("solid", fgColor="F2F2F2")
YEL = PatternFill("solid", fgColor="FFFF00"); DG = PatternFill("solid", fgColor="D9D9D9")
WHITE = PatternFill("solid", fgColor="FFFFFF")
thin = Side(style="thin", color="999999"); box = Border(left=thin, right=thin, top=thin, bottom=thin)
black = Side(style="thin"); blackbox = Border(left=black, right=black, top=black, bottom=black)
def F(size=9, **k): return Font(name="Arial", size=size, **k)
R = Alignment(horizontal="right", vertical="center"); C = Alignment(horizontal="center", vertical="center")
Lf = Alignment(vertical="center")


def out(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False, indent=2))
    sys.exit(code)


def load_config():
    try:
        with open(CONFIG) as f: return json.load(f)
    except FileNotFoundError:
        out({"ok": False, "error": "sin_configuracion",
             "ayuda": f"Falta {os.path.abspath(CONFIG)}. Copia clientes.example.json y llena los datos."}, 5)


def build(num, date, site, items, path, issuer, client):
    """Arma el invoice. El diseño es fijo: solo cambian los datos."""
    wb = Workbook(); ws = wb.active; ws.title = f"Invoice {num}"
    for col, w in zip("ABCDEFG", [16, 20, 13, 13, 18, 17, 16]): ws.column_dimensions[col].width = w

    def put(ref, v, font=None, fill=None, al=Lf, b=None, fmt=None):
        c = ws[ref]; c.value = v; c.font = font or F(); c.alignment = al
        if fill: c.fill = fill
        if b: c.border = b
        if fmt: c.number_format = fmt

    def band(r, fill):
        for col in "ABCDEFG": ws[f"{col}{r}"].fill = fill

    band(1, NAVY); band(2, NAVY)
    ws.merge_cells("A1:G1"); put("A1", client["titulo"], F(18, bold=True, color="FFFFFF"), NAVY, C)
    ws.merge_cells("A2:G2"); put("A2", "INVOICE", F(13, color="FFFFFF"), NAVY, C)
    ws.row_dimensions[1].height = 34; ws.row_dimensions[2].height = 22
    for r in range(3, 7): band(r, GREY); ws.row_dimensions[r].height = 17
    put("A3", client["emisor_nombre"], F(bold=True), GREY)
    put("A4", "Job site:", fill=GREY); put("B4", site, F(bold=True), GREY)
    put("A5", "Phone :", fill=GREY); put("B5", issuer["telefono"], fill=GREY)
    put("F3", "DATE", fill=GREY, al=R); put("G3", date, al=C, b=box, fill=WHITE)
    put("F4", "INVOICE #", fill=GREY, al=R); put("G4", num, al=C, b=box, fill=WHITE)
    put("F5", "Customer ID", fill=GREY, al=R); put("G5", None, b=box, fill=WHITE)
    put("A8", "BILL TO:", F(bold=True, color="FFFFFF"), NAVY); ws["B8"].fill = NAVY
    put("E8", "FOR:", F(bold=True, color="FFFFFF"), NAVY); ws["F8"].fill = NAVY
    left = [("[Name]", issuer["nombre"]), ("[Company Name]", client.get("emisor_empresa", "")),
            ("[e-mail]", issuer["email"]), ("[City, State, ZIP]", ""), ("Phone :", issuer["telefono"])]
    right = [(k, site if v == "{jobsite}" else v) for k, v in client["para"]]
    for i in range(5):
        r = 9 + i; ws.row_dimensions[r].height = 16
        put(f"A{r}", left[i][0]); put(f"B{r}", left[i][1])
        if i < len(right):
            put(f"E{r}", right[i][0]); ws.merge_cells(f"F{r}:G{r}")
            put(f"F{r}", right[i][1], F(bold=(i == 0)), YEL if right[i][0] == "[Job site]" else None)
    put("A15", "Sales Tax Rate:"); put("B15", None, b=blackbox)
    h = 17; band(h, NAVY); ws.row_dimensions[h].height = 20
    put(f"A{h}", "QUANTITY", F(bold=True, color="FFFFFF"), NAVY, C)
    ws.merge_cells(f"B{h}:E{h}"); put(f"B{h}", "DESCRIPTION", F(bold=True, color="FFFFFF"), NAVY, C)
    put(f"F{h}", "UNIT PRICE", F(bold=True, color="FFFFFF"), NAVY, C); put(f"G{h}", "AMOUNT", F(bold=True, color="FFFFFF"), NAVY, C)
    nrows = 7; first = h + 1; last = h + nrows
    for i, r in enumerate(range(first, last + 1)):
        ws.row_dimensions[r].height = 20; ws.merge_cells(f"B{r}:E{r}")
        for col in "ABCDEFG":
            ws[f"{col}{r}"].border = box
            if i % 2: ws[f"{col}{r}"].fill = GREY
        ws[f"F{r}"].number_format = ws[f"G{r}"].number_format = '$#,##0.00'
        ws[f"G{r}"].alignment = R
        if i < len(items):
            put(f"B{r}", items[i][0], F(bold=items[i][1] is None))
            if items[i][1] is not None: put(f"G{r}", items[i][1], al=R, fmt='$#,##0.00')
    t = last + 1
    for k, (lab, val, fill) in enumerate([("TOTAL", f"=SUM(G{first}:G{last})", None), ("TAX", None, GREY), ("FREIGHT", None, GREY)]):
        r = t + k; ws.row_dimensions[r].height = 18
        put(f"F{r}", lab, F(bold=(k == 0)), al=R)
        put(f"G{r}", val, F(10, bold=(k == 0)), fill, R, box, '$#,##0.00')
    p = t + 3; ws.row_dimensions[p].height = 22
    put(f"G{p}", f"=G{t}+N(G{t+1})+N(G{t+2})", F(11, bold=True), DG, R, box, '$#,##0.00')
    put(f"G{p+1}", "PAY THIS AMOUNT", F(8), DG, C, box)
    put(f"A{p}", "DIRECT ALL INQUIRIES TO:", F(bold=True))
    put(f"A{p+1}", issuer["nombre"]); put(f"A{p+2}", issuer["telefono"]); put(f"A{p+3}", f"email: {issuer['email']}")
    ws.merge_cells(f"A{p+5}:G{p+5}"); put(f"A{p+5}", "THANK YOU FOR YOUR BUSINESS!", F(9, bold=True, italic=True), al=C)
    ws.sheet_properties.pageSetUpPr.fitToPage = True; ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 1
    ws.print_area = f"A1:G{p+5}"; ws.print_options.horizontalCentered = True
    ws.sheet_view.showGridLines = False
    wb.save(path)


def to_pdf(xlsx):
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None, "LibreOffice no está instalado (sudo apt install -y libreoffice-calc)"
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, HOME=tmp)  # perfil temporal: evita bloqueos de LibreOffice
        r = subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", tmp, xlsx],
                           capture_output=True, text=True, timeout=180, env=env)
        src = os.path.join(tmp, os.path.basename(xlsx)[:-5] + ".pdf")
        if not os.path.exists(src):
            return None, (r.stderr or r.stdout or "falló la conversión a PDF").strip()
        dst = xlsx[:-5] + ".pdf"; shutil.move(src, dst)
        return dst, None


def load_state(clients):
    try:
        with open(STATE) as f: s = json.load(f)
    except FileNotFoundError:
        s = {"last": {}, "history": []}
    if not isinstance(s.get("last"), dict):  # formato viejo: un solo contador
        s["last"] = {c: s.get("last") for c in clients}
    return s


def save_state(s):
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(STATE, "w") as f: json.dump(s, f, indent=2, ensure_ascii=False)


def nxt(last):
    return f"{int(last)+1:04d}" if last else None


def main():
    cfg = load_config(); clients = cfg["clientes"]; issuer = cfg["emisor"]
    ap = argparse.ArgumentParser()
    ap.add_argument("--client", choices=list(clients))
    ap.add_argument("--date"); ap.add_argument("--site"); ap.add_argument("--items")
    ap.add_argument("--expected-total", type=float); ap.add_argument("--num")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--last", action="store_true"); ap.add_argument("--set-last")
    ap.add_argument("--clientes", action="store_true")
    a = ap.parse_args()
    s = load_state(clients)

    if a.clientes:
        out({"emisor": issuer, "clientes": {
            k: {"nombre": v["para"][0][1], "correo_para": v.get("correo_para"), "correo_cc": v.get("correo_cc"),
                "notas": v.get("notas", []), "ultimo": s["last"].get(k), "proximo": nxt(s["last"].get(k))}
            for k, v in clients.items()}})
    if a.last:
        out({"last": s["last"], "recent": s["history"][-5:]})
    if a.set_last:
        if not a.client: out({"ok": False, "error": "falta_cliente", "ayuda": "Usa --client con --set-last"}, 1)
        s["last"][a.client] = f"{int(a.set_last):04d}"; save_state(s)
        out({"ok": True, "client": a.client, "last": s["last"][a.client], "next": nxt(s["last"][a.client])})

    if not a.client:
        out({"ok": False, "error": "falta_cliente",
             "ayuda": f"Pregunta para qué cliente es: {', '.join(clients)}"}, 1)
    if not (a.site and a.items):
        out({"ok": False, "error": "faltan_datos", "ayuda": "Faltan --site y --items"}, 1)
    items = [(str(d), None if m is None else float(m)) for d, m in json.loads(a.items)]
    if len(items) > 7: out({"ok": False, "error": "demasiadas_filas", "ayuda": "Máximo 7 filas"}, 1)
    total = round(sum(m for _, m in items if m is not None), 2)
    if a.expected_total is not None and abs(total - a.expected_total) > 0.005:
        out({"ok": False, "error": "total_no_cuadra", "suma_lineas": total, "total_nota": a.expected_total}, 2)

    date = a.date or datetime.date.today().strftime("%d/%b/%Y")
    fp = hashlib.sha1(json.dumps([a.client, a.site.lower(), items]).encode()).hexdigest()[:12]
    dup = next((h for h in s["history"] if h.get("fp") == fp), None)
    if dup and not a.force:
        out({"ok": False, "error": "posible_duplicado", "igual_a_invoice": dup["num"], "fecha": dup["date"]}, 3)

    last = s["last"].get(a.client)
    if a.num: num = f"{int(a.num):04d}"
    elif last: num = nxt(last)
    else:
        out({"ok": False, "error": "sin_numero_inicial",
             "ayuda": f"Correr: invoice.py --client {a.client} --set-last <último número de este cliente>"}, 4)

    os.makedirs(OUT_DIR, exist_ok=True)
    client = clients[a.client]
    xlsx = os.path.join(OUT_DIR, f"INVOICE_{num}_{client['archivo']}.xlsx")
    build(num, date, a.site, items, xlsx, issuer, client)
    pdf, err = to_pdf(xlsx)

    if not last or int(num) > int(last): s["last"][a.client] = num
    s["history"].append({"client": a.client, "num": num, "date": date, "site": a.site, "total": total, "fp": fp})
    save_state(s)
    out({"ok": True, "client": a.client, "num": num, "date": date, "site": a.site, "total": total,
         "xlsx": xlsx, "pdf": pdf, "pdf_error": err})


if __name__ == "__main__":
    main()
