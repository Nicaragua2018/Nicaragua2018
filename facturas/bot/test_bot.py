"""Pruebas del bot de facturas (sin conexión a Telegram).

Correr:  python3 -m unittest facturas/bot/test_bot.py -v
Usa clientes.example.json y una carpeta temporal, así que no toca datos reales.
"""
import json, os, shutil, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp()
os.environ["FACTURAS_CLIENTES"] = os.path.join(HERE, "..", "clientes.example.json")
os.environ["FACTURAS_DIR"] = TMP
sys.path.insert(0, HERE)
import facturas_bot as fb  # noqa: E402

CLIENTS = json.load(open(os.environ["FACTURAS_CLIENTES"]))["clientes"]

NOTA = """Jobsite: 3155 sw 23 terrace.
Fecha: 30/11/2026
Second floor.
2902 blocks x 2=5804
38 lintels linear feet=266.
80 half blocks= 240.
3 labors (fligh block) 600
Total: 6910"""


class Parser(unittest.TestCase):
    def test_nota_tipica(self):
        d = fb.parse_note(NOTA, CLIENTS)
        self.assertEqual(d["site"], "3155 SW 23 Terrace")
        self.assertEqual(d["date"], "30/Nov/2026")
        self.assertIsNone(d["client"])
        self.assertEqual([(t, a) for t, a, _ in d["items"]], [
            ("Second Floor", None),
            ("2,902 Blocks @ $2.00", 5804),
            ("38 Lintels Linear Feet", 266),
            ("80 Half Blocks", 240),
            ("3 Labors (Fligh Block)", 600)])
        self.assertEqual(d["total"], 6910)
        self.assertEqual(d["expected"], 6910)
        self.assertIsNone(fb.missing(d, CLIENTS))

    def test_cliente_y_direccion_sin_etiqueta(self):
        d = fb.parse_note("cliente dos\n20850 nw 2nd ave, miami gardens\nBlock installing and labors 3500", CLIENTS)
        self.assertEqual(d["client"], "cliente2")
        self.assertEqual(d["site"], "20850 NW 2nd Ave, Miami Gardens")
        self.assertEqual(d["items"], [("Block Installing And Labors", 3500, None)])

    def test_encabezado_con_numero_y_dinero(self):
        d = fb.parse_note("Jobsite: 2280 sw 16 ct\n2 parapets\nBlock installing and move blocks $3,600", CLIENTS)
        self.assertEqual([(t, a) for t, a, _ in d["items"]], [("2 Parapets", None), ("Block Installing And Move Blocks", 3600)])

    def test_cuenta_que_no_cuadra(self):
        d = fb.parse_note("Jobsite: 1 Main St\n100 blocks x 2 = 300", CLIENTS)
        self.assertTrue(any("pero la nota dice" in w for w in d["avisos"]))

    def test_total_distinto(self):
        d = fb.parse_note("Jobsite: 1 Main St\nMaterials = 600\nTotal: 700", CLIENTS)
        self.assertIn("las líneas suman $600.00", fb.summary(d, CLIENTS))

    def test_direccion_dudosa(self):
        d = fb.parse_note("cliente uno\nJobsite: 100 sw 1 st\nMaterials = 600", CLIENTS)
        self.assertTrue(d["avisos"][0].startswith("⚠️⚠️ OJO"))

    def test_fechas(self):
        self.assertEqual(fb.parse_date("30 nov 2026"), "30/Nov/2026")
        self.assertEqual(fb.parse_date("30/Nov/2026"), "30/Nov/2026")
        self.assertEqual(fb.parse_date("12/23/26"), "23/Dec/2026")
        self.assertEqual(fb.parse_date("5 diciembre 2026"), "05/Dec/2026")
        self.assertIsNone(fb.parse_date("4 decks"))

    def test_faltantes(self):
        self.assertIn("jobsite", fb.missing(fb.parse_note("Materials = 600", CLIENTS), CLIENTS))
        self.assertIn("monto", fb.missing(fb.parse_note("hola", CLIENTS), CLIENTS))
        ocho = "Jobsite: 1 Main St\n" + "\n".join(f"item {i} = 10" for i in range(8))
        self.assertIn("solo admite 7", fb.missing(fb.parse_note(ocho, CLIENTS), CLIENTS))


class FakeTelegram:
    def __init__(self): self.sent = []
    def send(self, chat, text, buttons=None): self.sent.append(("msg", chat, text, buttons))
    def send_file(self, chat, path, caption=None): self.sent.append(("file", chat, path, caption))
    def answer(self, *a, **k): pass
    def last(self): return [s for s in self.sent if s[0] == "msg"][-1]
    def buttons(self): return [c for row in (self.last()[3] or []) for _, c in row]


def msg(user, text): return {"message": {"chat": {"id": user}, "from": {"id": user}, "text": text}}
def btn(user, data): return {"callback_query": {"id": "x", "from": {"id": user}, "message": {"chat": {"id": user}}, "data": data}}


class Conversacion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fb.run_invoice(["--client", "cliente1", "--set-last", "29"])
        fb.run_invoice(["--client", "cliente2", "--set-last", "31"])

    def setUp(self):
        self.tg = FakeTelegram()
        self.bot = fb.Bot(self.tg, CLIENTS, allowed={111}, admin=999, state_path=os.path.join(TMP, "estado_bot.json"))

    def test_desconocido_pide_permiso_y_admin_autoriza(self):
        self.bot.handle(msg(222, NOTA))
        to_222 = [s for s in self.tg.sent if s[0] == "msg" and s[1] == 222]
        self.assertIn("Le pedí permiso", to_222[-1][2])
        req = [s for s in self.tg.sent if s[0] == "msg" and s[1] == 999][-1]
        self.assertIn("quiere usar el bot", req[2])
        self.assertEqual(req[3][0][0][1], "auth:222")
        self.bot.handle(btn(111, "auth:222"))   # 111 no es admin: no puede autorizar
        self.assertNotIn(222, self.bot.allowed)
        self.bot.handle(btn(999, "auth:222"))
        self.assertIn(222, self.bot.allowed)
        self.assertIn("Ya puedes usar el bot", [s for s in self.tg.sent if s[1] == 222][-1][2])

    def test_primero_queda_de_admin(self):
        path = os.path.join(TMP, "estado_nuevo.json")
        tg = FakeTelegram()
        bot = fb.Bot(tg, CLIENTS, allowed=set(), admin=None, state_path=path)
        bot.handle(msg(555, "hola"))
        self.assertEqual(bot.admin, 555)
        self.assertIn("quedaste como administrador", tg.sent[0][2])
        bot2 = fb.Bot(tg, CLIENTS, allowed=set(), admin=None, state_path=path)  # tras reinicio
        self.assertEqual(bot2.admin, 555)
        bot2.handle(msg(666, "hola"))
        self.assertNotIn(666, bot2.allowed)
        self.assertIn("Le pedí permiso", [x for x in tg.sent if x[1] == 666][-1][2])
        self.assertIn("auth:666", str([x for x in tg.sent if x[1] == 555][-1][3]))

    def test_flujo_completo(self):
        self.bot.handle(msg(111, NOTA))
        self.assertIn("¿Para qué cliente", self.tg.last()[2])
        self.assertEqual(self.tg.buttons(), ["cli:cliente1", "cli:cliente2"])
        self.bot.handle(btn(111, "cli:cliente2"))
        self.assertIn("Invoice para Cliente Dos", self.tg.last()[2])
        self.assertIn("TOTAL: $6,910.00", self.tg.last()[2])
        self.bot.handle(btn(111, "ok"))
        files = [s for s in self.tg.sent if s[0] == "file"]
        to_user = [f for f in files if f[1] == 111]
        self.assertEqual([os.path.basename(f[2]) for f in to_user], ["INVOICE_0032_CLIENTE2.pdf", "INVOICE_0032_CLIENTE2.xlsx"])
        self.assertTrue(any(f[1] == 999 for f in files), "el admin recibe copia")
        self.assertIn("Listo, Invoice #0032 para Cliente Dos", self.tg.last()[2])
        self.bot.handle(btn(111, "mail"))
        mail = self.tg.last()[2]
        self.assertIn("Asunto: Invoice #0032 - 3155 SW 23 Terrace - $6,910.00", mail)
        self.assertIn("pm@example.com", mail)
        # la misma nota otra vez: pide confirmar el duplicado
        self.bot.handle(msg(111, "cliente dos\n" + NOTA))
        self.bot.handle(btn(111, "ok"))
        self.assertIn("Ya hice un invoice igual: el #0032", self.tg.last()[2])
        self.assertEqual(self.tg.buttons(), ["force", "no"])
        self.bot.handle(btn(111, "no"))
        self.assertIn("Cancelado", self.tg.last()[2])

    def test_numeracion_separada(self):
        self.bot.handle(msg(111, "cliente uno\nJobsite: 77 sw 7 ct\nMaterials = 600"))
        self.bot.handle(btn(111, "ok"))
        self.assertIn("Invoice #0030 para Cliente Uno", self.tg.last()[2])

    def test_total_no_cuadra_ofrece_usar_suma(self):
        self.bot.handle(msg(111, "cliente uno\nJobsite: 1 Main St\nMaterials = 600\nTotal: 700"))
        self.assertIn("Usar la suma $600.00", self.tg.last()[3][0][0][0])

    def test_pendiente_sobrevive_reinicio(self):
        self.bot.handle(msg(111, "Jobsite: 5 Main St\nMaterials = 100"))
        bot2 = fb.Bot(self.tg, CLIENTS, allowed={111}, admin=None, state_path=os.path.join(TMP, "estado_bot.json"))
        bot2.handle(btn(111, "cli:cliente1"))
        self.assertIn("5 Main St", self.tg.last()[2])


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
