"""Pantalla de las tres webs (L5): frescura G4, G3 al servir y rutas HTTP."""

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from provisio.ciclo_vida import web as orq
from provisio.l5_presentacion import server
import web_fixtures as fx

CAPTURA = datetime(2026, 12, 10, 5, 0, tzinfo=timezone.utc)
LISTA = str(RAIZ / "lista-roja.example.txt")


def snapshot():
    salida = Path(tempfile.mkdtemp())
    assert fx.genera_snapshot(salida, ahora=CAPTURA) == 0
    return salida / "actual"


class TestG4Frescura(unittest.TestCase):
    def setUp(self):
        self.snap = snapshot()

    def test_tres_dias_es_desactualizado(self):
        estado, b = orq.board_para_pantalla(self.snap, LISTA, ahora=CAPTURA + timedelta(days=3))
        self.assertEqual(estado, 200)
        self.assertTrue(b["frescura"]["desactualizado"])

    def test_dos_horas_no_lleva_aviso(self):
        _, b = orq.board_para_pantalla(self.snap, LISTA, ahora=CAPTURA + timedelta(hours=2))
        self.assertFalse(b["frescura"]["desactualizado"])

    def test_el_umbral_es_36_horas(self):
        _, b35 = orq.board_para_pantalla(self.snap, LISTA, ahora=CAPTURA + timedelta(hours=35))
        _, b37 = orq.board_para_pantalla(self.snap, LISTA, ahora=CAPTURA + timedelta(hours=37))
        self.assertEqual((b35["frescura"]["desactualizado"], b37["frescura"]["desactualizado"]),
                         (False, True))


class TestG3AlServir(unittest.TestCase):
    def test_termino_en_el_board_bloquea(self):
        snap = snapshot()
        lista = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False)
        lista.write("web-b\\.example\n")
        lista.close()
        estado, cuerpo = orq.board_para_pantalla(snap, lista.name)
        self.assertEqual((estado, cuerpo["error"]), (503, "g3"))
        self.assertNotIn("web-b", json.dumps(cuerpo))

    def test_sin_lista_bloquea(self):
        estado, cuerpo = orq.board_para_pantalla(snapshot(), "/no/existe.txt")
        self.assertEqual((estado, cuerpo["error"]), (503, "g3"))

    def test_lista_de_ejemplo_deja_pasar_el_board(self):
        estado, b = orq.board_para_pantalla(snapshot(), LISTA)
        self.assertEqual(estado, 200)
        self.assertEqual([s["id"] for s in b["sitios"]], ["web-a", "web-b", "web-c"])


class TestServidor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd, _ = server.make_server(port=0, snapshot_web=snapshot(), lista_roja=LISTA,
                                          bind="127.0.0.1")
        cls.base = "http://127.0.0.1:%d" % cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        server.Handler.snapshot_web = None
        server.Handler.lista_roja = None

    def get(self, ruta):
        with urllib.request.urlopen(self.base + ruta, timeout=5) as r:
            return r.status, r.read().decode("utf-8")

    def test_api_web(self):
        estado, cuerpo = self.get("/api/web")
        b = json.loads(cuerpo)
        self.assertEqual(estado, 200)
        self.assertEqual(b["sitios"][2]["s2"]["estado"], "na_estructural")
        self.assertIn("frescura", b)

    def test_pagina(self):
        estado, html = self.get("/web")
        self.assertEqual(estado, 200)
        self.assertIn("web.js", html)
        _, js = self.get("/web.js")
        self.assertIn("/api/web", js)

    def test_sin_lista_no_arranca(self):
        with self.assertRaises(SystemExit):
            server.main(["--snapshot-web", "x"])


if __name__ == "__main__":
    unittest.main()
