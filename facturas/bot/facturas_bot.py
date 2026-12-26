#!/usr/bin/env python3
"""Bot de Telegram para hacer invoices, sin IA.

Lee la nota tal como la escribe el usuario, la convierte en conceptos y montos,
pide confirmación con botones y devuelve el PDF y el Excel generados por
scripts/invoice.py. No usa OpenRouter ni ningún modelo: no gasta saldo.

Configuración por variables de entorno (ver facturas-bot.env.example):
  TELEGRAM_TOKEN      token del bot (de @BotFather)
  ALLOWED_USER_IDS    (opcional) IDs de Telegram autorizados, separados por coma
  ADMIN_CHAT_ID       (opcional) administrador: recibe copias y autoriza a otros.
                      Si no se pone, el primero que le escribe al bot queda de administrador.
  FACTURAS_CLIENTES   (opcional) ruta a clientes.json
  FACTURAS_DIR        (opcional) carpeta de salida, por defecto ~/facturas
  BOT_TZ              (opcional) zona horaria para la fecha, por defecto America/New_York
"""
import datetime, json, os, re, subprocess, sys, time, urllib.error, urllib.request, uuid
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
INVOICE = os.path.join(HERE, "..", "scripts", "invoice.py")
CONFIG = os.environ.get("FACTURAS_CLIENTES", os.path.join(HERE, "..", "clientes.json"))
TZ = ZoneInfo(os.environ.get("BOT_TZ", "America/New_York"))
MAX_ROWS = 7

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTH_IN = {m.lower(): i + 1 for i, m in enumerate(MONTHS)}
MONTH_IN.update({"ene": 1, "abr": 4, "ago": 8, "dic": 12, "sept": 9,
                 "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
                 "agosto": 8, "septiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12})
DIRECTIONS = {"sw", "nw", "ne", "se", "n", "s", "e", "w"}
NUM = r"\$?\d[\d,]*(?:\.\d+)?"


# ----------------------------------------------------------------- lectura de la nota

def money(s):
    return float(s.replace("$", "").replace(",", ""))


def fmt_money(x):
    return f"${x:,.2f}"


def cap_words(text):
    """Primera letra de cada palabra en mayúscula, sin tocar el resto ('2nd' queda igual)."""
    out = []
    for w in text.split():
        i = next((k for k, ch in enumerate(w) if ch.isalnum()), None)
        if i is not None and w[i].isalpha():
            w = w[:i] + w[i].upper() + w[i + 1:]
        out.append(w)
    return " ".join(out)


def normalize_site(site):
    site = site.strip().rstrip(".").strip()
    words = []
    for w in site.split():
        core = w.strip(",").lower()
        if core in DIRECTIONS:
            words.append(w.upper())
        elif re.fullmatch(r"\d+(st|nd|rd|th)?,?", core):
            words.append(w.lower())
        else:
            words.append(w[:1].upper() + w[1:].lower())
    return " ".join(words)


def parse_date(text):
    """Devuelve la fecha como 30/Nov/2026, o None si no la reconoce."""
    t = text.strip().lower().rstrip(".")
    today = datetime.datetime.now(TZ).date()
    m = re.fullmatch(r"(\d{1,2})[/\-. ]+([a-záéíóú]+)\.?[/\-. ]*(\d{2,4})?", t)
    if m:
        tok = m.group(2)
        mon = MONTH_IN.get(tok) or (MONTH_IN.get(tok[:3]) if len(tok) <= 4 else None)
        if mon:
            year = int(m.group(3)) if m.group(3) else today.year
            year += 2000 if year < 100 else 0
            return f"{int(m.group(1)):02d}/{MONTHS[mon-1]}/{year}"
    m = re.fullmatch(r"(\d{1,2})[/\-.](\d{1,2})(?:[/\-.](\d{2,4}))?", t)
    if m:  # en EE. UU. escriben mes/día
        mon, day = int(m.group(1)), int(m.group(2))
        if mon > 12 and day <= 12: mon, day = day, mon
        if 1 <= mon <= 12 and 1 <= day <= 31:
            year = int(m.group(3)) if m.group(3) else today.year
            year += 2000 if year < 100 else 0
            return f"{day:02d}/{MONTHS[mon-1]}/{year}"
    return None


def find_client(text, clients):
    low = text.lower()
    hits = [k for k, c in clients.items() if any(re.search(r"(?<![a-z])" + re.escape(a) + r"(?![a-z])", low)
                                                  for a in c.get("alias", []) + [k])]
    return hits[0] if len(hits) == 1 else None


def parse_item(line):
    """Una línea de la nota -> (descripción, monto o None, aviso o None)."""
    raw = line.strip().rstrip(".").strip()
    if "=" in raw:
        left, right = raw.rsplit("=", 1)
        nums = re.findall(NUM, right)
        amount = money(nums[-1]) if nums else None
        desc = left.strip()
    else:
        m = re.search(r"^(.*?[^\d,.$\s])\s*(" + NUM + r")\s*$", raw)
        if m and re.search(r"[a-zA-Z)]", m.group(1)):
            desc, amount = m.group(1).strip(), money(m.group(2))
        else:
            desc, amount = raw, None
    desc = desc.rstrip(":-–").strip()
    warn = None
    m = re.fullmatch(r"(\d[\d,]*)\s+(.+?)\s*[x×*@]\s*\$?(\d+(?:\.\d+)?)", desc, re.I)
    if m:  # "2902 blocks x 2" -> "2,902 Blocks @ $2.00"
        qty, what, price = int(m.group(1).replace(",", "")), m.group(2), float(m.group(3))
        desc = f"{qty:,} {cap_words(what)} @ {fmt_money(price)}"
        if amount is not None and abs(qty * price - amount) > 0.005:
            warn = f"{qty:,} x {fmt_money(price)} = {fmt_money(qty*price)}, pero la nota dice {fmt_money(amount)}"
    else:
        desc = cap_words(desc)
    return desc, amount, warn


def parse_note(text, clients):
    """Convierte la nota en un borrador de invoice. Nunca falla: lo que no entiende va en 'problemas'."""
    d = {"client": find_client(text, clients), "site": None, "date": None, "items": [],
         "expected": None, "avisos": [], "problemas": []}
    for line in text.splitlines():
        s = line.strip()
        if not s: continue
        low = s.lower()
        key, _, rest = s.partition(":")
        k = key.strip().lower()
        if k in ("jobsite", "job site", "sitio", "direccion", "dirección", "address", "site"):
            d["site"] = normalize_site(rest); continue
        if k in ("fecha", "date"):
            d["date"] = parse_date(rest)
            if not d["date"]: d["problemas"].append(f"No entendí la fecha «{rest.strip()}»")
            continue
        if k in ("cliente", "client", "para", "for"):
            c = find_client(rest, clients)
            if c: d["client"] = c
            else: d["problemas"].append(f"No reconozco el cliente «{rest.strip()}»")
            continue
        if re.match(r"^\s*total\b", low):
            nums = re.findall(NUM, s)
            if nums: d["expected"] = money(nums[-1])
            continue
        if parse_date(s):
            d["date"] = parse_date(s); continue
        if find_client(s, clients) and not re.search(r"\d", s):
            continue  # línea que solo dice el cliente
        d["items"].append(parse_item(s))
    if not d["site"] and d["items"] and d["items"][0][1] is None and re.match(r"^\d{3,}\s+\w", d["items"][0][0]):
        # primera línea sin monto que empieza con número: parece una dirección
        d["site"] = normalize_site(d["items"].pop(0)[0])
    return finish(d, clients)


def finish(d, clients):
    """Calcula total y avisos del borrador (se vuelve a llamar si cambia el cliente)."""
    d["avisos"] = [w for _, _, w in d["items"] if w]
    d["total"] = round(sum(a for _, a, _ in d["items"] if a is not None), 2)
    if d["client"] and d["site"]:
        for bad, good in clients[d["client"]].get("direcciones_dudosas", {}).items():
            if d["site"].lower() == bad.lower():
                d["avisos"].insert(0, f"⚠️⚠️ OJO CON LA DIRECCIÓN: escribiste {bad}. ¿No será {good}? Confírmala antes de mandarlo.")
    return d


def missing(d, clients):
    """Lo que falta para poder generar, en orden."""
    if not d["items"] or all(a is None for _, a, _ in d["items"]):
        return "No encontré ningún monto. Escribe cada concepto con su monto, por ejemplo: «80 half blocks = 240»."
    if len(d["items"]) > MAX_ROWS:
        return f"La nota tiene {len(d['items'])} líneas y el invoice solo admite {MAX_ROWS}. Junta algunas y vuelve a mandarla."
    if not d["site"]:
        return "Falta el jobsite. Agrega una línea como «Jobsite: 3155 SW 23 Terrace» y vuelve a mandar la nota."
    return None


def summary(d, clients):
    c = clients[d["client"]]["nombre_corto"] if d["client"] else "❓ (falta)"
    lines = [f"📄 Invoice para {c}", f"Jobsite: {d['site']}",
             f"Fecha: {d['date'] or datetime.datetime.now(TZ).strftime('%d/%b/%Y') + ' (hoy)'}", ""]
    for desc, amount, _ in d["items"]:
        lines.append(f"• {desc}: {fmt_money(amount)}" if amount is not None else f"▪️ {desc}")
    lines += ["", f"TOTAL: {fmt_money(d['total'])}"]
    if d["expected"] is not None and abs(d["expected"] - d["total"]) > 0.005:
        lines.append(f"❌ La nota dice Total {fmt_money(d['expected'])}, pero las líneas suman {fmt_money(d['total'])}.")
    for w in d["avisos"] + d["problemas"]:
        lines.append(w if w.startswith("⚠") else f"⚠️ {w}")
    return "\n".join(lines)


def email_text(res, d, clients):
    c = clients[res["client"]]
    body = [f"- {desc}: {fmt_money(a)}" for desc, a, _ in d["items"] if a is not None]
    body.append(f"- Total: {fmt_money(res['total'])}")
    cc = c.get("correo_cc")
    parts = ["Good morning,", "",
             f"Please find attached Invoice #{res['num']} for the work completed at the {res['site']} job site:", "",
             *body, ""]
    if cc: parts += [f"Cc: {cc} for review and approval.", ""]
    parts += ["Please let me know if you need any additional information.", "", "Thank you,", *c.get("firma", [])]
    head = [f"Para: {c.get('correo_para') or '(sin correo configurado)'}"]
    if cc: head.append(f"Cc: {cc}")
    head.append(f"Asunto: Invoice #{res['num']} - {res['site']} - {fmt_money(res['total'])}")
    return "📧 Correo listo para copiar (adjunta el PDF):\n\n" + "\n".join(head) + "\n\n" + "\n".join(parts)


# ----------------------------------------------------------------- generación

def run_invoice(args):
    r = subprocess.run([sys.executable, INVOICE, *args], capture_output=True, text=True, timeout=300,
                       env=dict(os.environ, FACTURAS_CLIENTES=os.path.abspath(CONFIG)))
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return {"ok": False, "error": "fallo_script", "detalle": (r.stderr or r.stdout)[-500:]}


def generate(d, force=False):
    items = [[desc, a] for desc, a, _ in d["items"]]
    args = ["--client", d["client"], "--site", d["site"], "--items", json.dumps(items, ensure_ascii=False)]
    if d["date"]: args += ["--date", d["date"]]
    if force: args.append("--force")
    return run_invoice(args)


# ----------------------------------------------------------------- Telegram

class Telegram:
    def __init__(self, token):
        self.base = f"https://api.telegram.org/bot{token}/"

    def call(self, method, http_timeout=30, **params):
        data = json.dumps(params).encode()
        req = urllib.request.Request(self.base + method, data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=http_timeout) as r:
            return json.load(r)["result"]

    def send(self, chat, text, buttons=None):
        p = {"chat_id": chat, "text": text}
        if buttons:
            p["reply_markup"] = {"inline_keyboard": [[{"text": t, "callback_data": c} for t, c in row] for row in buttons]}
        return self.call("sendMessage", **p)

    def send_file(self, chat, path, caption=None):
        boundary = uuid.uuid4().hex
        fields = {"chat_id": str(chat)}
        if caption: fields["caption"] = caption
        body = b""
        for k, v in fields.items():
            body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
        with open(path, "rb") as f:
            body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"document\"; "
                     f"filename=\"{os.path.basename(path)}\"\r\nContent-Type: application/octet-stream\r\n\r\n").encode()
            body += f.read() + f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(self.base + "sendDocument", data=body,
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)["result"]

    def answer(self, cb_id, text=None):
        p = {"callback_query_id": cb_id}
        if text: p["text"] = text
        try: self.call("answerCallbackQuery", **p)
        except Exception: pass


HELP = ("👋 Hola. Mándame la nota del trabajo como siempre y te devuelvo el invoice en PDF y Excel.\n\n"
        "Ejemplo:\n"
        "{cliente}\n"
        "Jobsite: 3155 sw 23 terrace\n"
        "Fecha: 30/11/2026\n"
        "Second floor\n"
        "2902 blocks x 2 = 5804\n"
        "80 half blocks = 240\n"
        "Total: 6044\n\n"
        "• Cada concepto con su monto (después del «=» o al final de la línea).\n"
        "• Una línea sin monto sale como título en negrita.\n"
        "• Si no pones la fecha, uso la de hoy. Si no pones el cliente, te pregunto.\n\n"
        "Comandos: /ultimo (últimos números) · /cancelar (borra la nota pendiente) · /id (tu ID)")


class Bot:
    def __init__(self, tg, clients, allowed, admin=None, state_path=None):
        self.tg, self.clients, self.allowed, self.admin = tg, clients, set(allowed), admin
        self.state_path = state_path
        self.pending = {}   # chat -> borrador esperando confirmación
        self.done = {}      # chat -> (resultado, borrador) del último invoice, para el correo
        self.requested = set()  # usuarios que ya pidieron permiso
        if state_path and os.path.exists(state_path):
            try:
                s = json.load(open(state_path))
                self.pending = {int(k): v for k, v in s.get("pending", {}).items()}
                self.done = {int(k): v for k, v in s.get("done", {}).items()}
                self.allowed |= {int(x) for x in s.get("allowed", [])}
                if self.admin is None and s.get("admin"): self.admin = int(s["admin"])
            except Exception:
                pass
        if self.admin: self.allowed.add(self.admin)

    def save(self):
        if not self.state_path: return
        tmp = self.state_path + ".tmp"
        with open(tmp, "w") as f: json.dump({"pending": self.pending, "done": self.done, "admin": self.admin,
                                     "allowed": sorted(self.allowed)}, f, ensure_ascii=False)
        os.replace(tmp, self.state_path)

    # --- botones
    def client_buttons(self):
        row = [(c["nombre_corto"], f"cli:{k}") for k, c in self.clients.items()]
        return [row[i:i + 3] for i in range(0, len(row), 3)]

    def confirm_buttons(self, d):
        rows = []
        if d["expected"] is not None and abs(d["expected"] - d["total"]) > 0.005:
            rows.append([(f"✅ Usar la suma {fmt_money(d['total'])}", "ok")])
        else:
            rows.append([("✅ Generar", "ok")])
        rows.append([("🔁 Cambiar cliente", "chg"), ("✏️ Corregir", "fix"), ("❌ Cancelar", "no")])
        return rows

    # --- entrada
    def handle(self, upd):
        if "message" in upd:
            m = upd["message"]; chat = m["chat"]["id"]; user = m.get("from", {}).get("id")
            text = (m.get("text") or "").strip()
            if text.startswith("/id"):
                return self.tg.send(chat, f"Tu ID de Telegram es {user}.")
            if user not in self.allowed:
                return self.on_stranger(chat, user, m.get("from", {}))
            return self.on_text(chat, text)
        if "callback_query" in upd:
            q = upd["callback_query"]; user = q["from"]["id"]
            chat = q["message"]["chat"]["id"]
            if user not in self.allowed:
                return self.tg.answer(q["id"], "No autorizado")
            self.tg.answer(q["id"])
            data = q.get("data", "")
            if data.startswith(("auth:", "deny:")):
                return self.on_auth(chat, user, data)
            return self.on_button(chat, data)

    def on_stranger(self, chat, user, who):
        """Alguien no autorizado escribe: el primero queda de administrador; los demás piden permiso."""
        name = " ".join(x for x in (who.get("first_name"), who.get("last_name")) if x) or str(user)
        if self.admin is None and not self.allowed:
            self.admin = user; self.allowed.add(user); self.save()
            self.tg.send(chat, f"✅ {name}, quedaste como administrador de este bot. Recibirás una copia de cada "
                               "invoice y los avisos de error. Cuando otra persona le escriba al bot, te llegará "
                               "un botón para autorizarla.")
            return self.on_text(chat, "/start")
        if user in self.requested:
            return self.tg.send(chat, "⏳ Ya le pedí permiso al administrador. Te aviso cuando te autorice.")
        self.requested.add(user)
        self.tg.send(chat, "👋 Hola. Le pedí permiso al administrador para que puedas usar este bot. Te aviso cuando te autorice.")
        if self.admin:
            self.tg.send(self.admin, f"🔔 {name} (ID {user}) quiere usar el bot de facturas.",
                         [[(f"✅ Autorizar a {name}", f"auth:{user}"), ("🚫 No", f"deny:{user}")]])

    def on_auth(self, chat, user, data):
        if user != self.admin:
            return self.tg.send(chat, "Solo el administrador puede autorizar personas.")
        action, _, target = data.partition(":")
        target = int(target)
        self.requested.discard(target)
        if action == "auth":
            self.allowed.add(target); self.save()
            self.tg.send(chat, "✅ Autorizado. Ya puede usar el bot.")
            first = next(iter(self.clients.values()), {}).get("nombre_corto", "Cliente")
            return self.tg.send(target, "✅ Ya puedes usar el bot.\n\n" + HELP.replace("{cliente}", first))
        self.tg.send(chat, "Listo, no lo autoricé.")
        return self.tg.send(target, "El administrador no autorizó el acceso a este bot.")

    def on_text(self, chat, text):
        low = text.lower()
        if not text or low.startswith(("/start", "/ayuda", "/help")):
            first = next(iter(self.clients.values()), {}).get("nombre_corto", "Cliente")
            return self.tg.send(chat, HELP.replace("{cliente}", first))
        if low.startswith("/cancelar"):
            self.pending.pop(chat, None); self.save()
            return self.tg.send(chat, "Listo, borré la nota pendiente.")
        if low.startswith("/ultimo"):
            info = run_invoice(["--clientes"]).get("clientes", {})
            lines = [f"• {self.clients[k]['nombre_corto']}: último {v.get('ultimo') or '—'}, próximo {v.get('proximo') or '—'}"
                     for k, v in info.items() if k in self.clients]
            return self.tg.send(chat, "Números de invoice:\n" + "\n".join(lines))
        if text.startswith("/"):
            return self.tg.send(chat, "No conozco ese comando. Escribe /ayuda.")
        d = parse_note(text, self.clients)
        err = missing(d, self.clients)
        if err:
            return self.tg.send(chat, "🤔 " + err)
        self.pending[chat] = d; self.save()
        if not d["client"]:
            return self.tg.send(chat, "¿Para qué cliente es este invoice?", self.client_buttons())
        return self.tg.send(chat, summary(d, self.clients) + "\n\n¿Lo genero?", self.confirm_buttons(d))

    def on_button(self, chat, data):
        if data.startswith("mail"):
            last = self.done.get(chat)
            if not last: return self.tg.send(chat, "No encuentro el último invoice. Genera uno primero.")
            return self.tg.send(chat, email_text(last[0], last[1], self.clients))
        d = self.pending.get(chat)
        if not d:
            return self.tg.send(chat, "Esa nota ya no está pendiente. Mándamela de nuevo.")
        if data.startswith("cli:"):
            key = data[4:]
            if key not in self.clients: return
            d["client"] = key; finish(d, self.clients); self.save()
            return self.tg.send(chat, summary(d, self.clients) + "\n\n¿Lo genero?", self.confirm_buttons(d))
        if data == "chg":
            return self.tg.send(chat, "¿Para qué cliente es?", self.client_buttons())
        if data == "fix":
            return self.tg.send(chat, "✏️ Mándame la nota corregida completa y la reviso de nuevo.")
        if data == "no":
            self.pending.pop(chat, None); self.save()
            return self.tg.send(chat, "Cancelado. No se generó nada.")
        if data in ("ok", "force"):
            if not d.get("client"):
                return self.tg.send(chat, "¿Para qué cliente es?", self.client_buttons())
            return self.make(chat, d, force=(data == "force"))

    def make(self, chat, d, force=False):
        self.tg.send(chat, "⏳ Generando el invoice…")
        res = generate(d, force)
        if not res.get("ok"):
            e = res.get("error")
            if e == "posible_duplicado":
                return self.tg.send(chat, f"⚠️ Ya hice un invoice igual: el #{res['igual_a_invoice']} del {res['fecha']}. "
                                          "¿Me la mandaste dos veces sin querer?",
                                    [[("Es otro trabajo, generar", "force"), ("❌ Cancelar", "no")]])
            if e == "sin_numero_inicial":
                self.notify_admin(f"⚠️ Falta fijar el número inicial de {self.clients[d['client']]['nombre_corto']}: "
                                  f"invoice.py --client {d['client']} --set-last N")
                return self.tg.send(chat, "⚠️ Todavía no sé cuál fue el último número de invoice de este cliente. "
                                          "Ya le avisé al administrador; la nota queda guardada.")
            self.notify_admin(f"⚠️ Error generando invoice: {json.dumps(res, ensure_ascii=False)[:800]}")
            return self.tg.send(chat, "❌ Hubo un problema al generar el invoice. Ya le avisé al administrador.")
        self.pending.pop(chat, None)
        self.done[chat] = (res, d); self.save()
        name = self.clients[res["client"]]["nombre_corto"]
        cap = f"Invoice #{res['num']} · {name} · {fmt_money(res['total'])}"
        sent = []
        for path in (res.get("pdf"), res.get("xlsx")):
            if path:
                self.tg.send_file(chat, path, cap); sent.append(path)
        msg = f"✅ Listo, Invoice #{res['num']} para {name}\n{res['site']} — {res['date']}\nTotal: {fmt_money(res['total'])}"
        if not res.get("pdf"):
            msg += "\n⚠️ No se pudo hacer el PDF, te mando solo el Excel."
            self.notify_admin(f"⚠️ Falló el PDF del invoice #{res['num']}: {res.get('pdf_error')}")
        avisos = [w for w in d["avisos"] if w.startswith("⚠")]
        if avisos: msg += "\n\n" + "\n".join(avisos)
        self.tg.send(chat, msg, [[("📧 Preparar correo", "mail")]])
        if self.admin and self.admin != chat and res.get("pdf"):
            try: self.tg.send_file(self.admin, res["pdf"], "Copia: " + cap)
            except Exception: pass

    def notify_admin(self, text):
        if self.admin:
            try: self.tg.send(self.admin, text)
            except Exception: pass


def main():
    token = os.environ.get("TELEGRAM_TOKEN")
    if not token: sys.exit("Falta TELEGRAM_TOKEN")
    allowed = {int(x) for x in os.environ.get("ALLOWED_USER_IDS", "").replace(" ", "").split(",") if x}
    admin = int(os.environ["ADMIN_CHAT_ID"]) if os.environ.get("ADMIN_CHAT_ID") else None
    clients = json.load(open(CONFIG))["clientes"]
    out_dir = os.environ.get("FACTURAS_DIR", os.path.join(os.path.expanduser("~"), "facturas"))
    os.makedirs(out_dir, exist_ok=True)
    tg = Telegram(token)
    bot = Bot(tg, clients, allowed, admin, os.path.join(out_dir, "bot_estado.json"))
    if not bot.admin:
        print("Sin administrador todavía: la primera persona que le escriba al bot quedará como administrador.", flush=True)
    print("Bot de facturas iniciado", flush=True)
    offset, wait = None, 1
    while True:
        try:
            params = {"timeout": 50, "allowed_updates": ["message", "callback_query"]}
            if offset: params["offset"] = offset
            ups = tg.call("getUpdates", http_timeout=70, **params)
            wait = 1
        except Exception as e:
            print(f"Error de conexión: {e}", flush=True); time.sleep(wait); wait = min(wait * 2, 60); continue
        for u in ups:
            offset = u["update_id"] + 1
            try:
                bot.handle(u)
            except Exception as e:
                print(f"Error procesando mensaje: {e!r}", flush=True)
                chat = (u.get("message") or u.get("callback_query", {}).get("message") or {}).get("chat", {}).get("id")
                if chat:
                    try: tg.send(chat, "❌ Algo falló procesando tu mensaje. Inténtalo otra vez o avisa al administrador.")
                    except Exception: pass


if __name__ == "__main__":
    main()
