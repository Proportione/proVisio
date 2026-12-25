"""Cuatro KPI de las tres webs, lectura del brazo R con citas, y verja G3 (lista roja).

Snapshot de fixture: el que produce la captura sobre el Google sintético de
`web_fixtures.py`. Cada cifra de la vista y su cita quedan fijadas aquí.
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from provisio.ciclo_vida import web as orq
from provisio.gobernanza import lista_roja
from provisio.l2_normalizacion import tri_estado
from test_captura_web import AHORA, corre, google
import web_fixtures as fx


def lista(*terminos):
    f = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
    f.write("# lista sintética de prueba\n" + "\n".join(terminos) + "\n")
    f.close()
    return f.name


LISTA = lista("proyecto-secreto-x", "cliente-oculto")


def board_de(g=None, cfg=None):
    _, _, salida = corre(g or google(), cfg)
    return orq.board_completo(salida / "actual")


def lectura(board, sitio, kpi):
    return next(a for a in board["lecturas"] if a["sitio"] == sitio and a["kpi"] == kpi)


class TestKpiYLectura(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = board_de()

    def test_visibilidad(self):
        k = self.b["sitios"][0]["kpis"]["visibilidad"]
        self.assertEqual((k["impresiones"], k["clics"], k["variacion_impresiones"], k["peso_marca"]),
                         (9000, 120, 0.125, 0.033))
        a = lectura(self.b, "web-a", "visibilidad")
        self.assertEqual(a["texto"], "9.000 impresiones y 120 clics; impresiones +12 % frente a "
                                     "los 28 días anteriores (8.000); la marca pesa el 3,3 %.")
        self.assertEqual(a["citas"], ["s1.web-a.totales", "s1.web-a.marca"])

    def test_contacto_valor_traza_y_na(self):
        a = lectura(self.b, "web-a", "contacto")
        self.assertEqual(a["texto"], "3 señales de contacto en 950 sesiones: generate_lead 3 "
                                     "(señal web, no lead del CRM).")
        b = lectura(self.b, "web-b", "contacto")
        self.assertEqual(b["texto"], "1 señal de contacto en 11 sesiones: generate_lead 1 "
                                     "(señal web, no lead del CRM). Traza: GA4 solo cuenta a "
                                     "quien acepta cookies.")
        c = lectura(self.b, "web-c", "contacto")
        self.assertEqual(c["texto"], "N/A estructural: sin GA4 por diseño (analítica sin cookies).")
        self.assertIsNone(self.b["sitios"][2]["kpis"]["contacto"]["valor"])

    def test_servicios(self):
        self.assertEqual(lectura(self.b, "web-a", "servicios")["texto"],
                         "Consultoría concentra 80 clics y 4.000 impresiones.")

    def test_paises(self):
        a = lectura(self.b, "web-a", "paises")
        self.assertEqual(a["texto"], "Perú: CTR del 4,3 % con 700 impresiones; "
                                     "España: CTR del 0,8 % con 6.000 impresiones.")
        self.assertEqual(a["citas"], ["s1.web-a.paises"])

    def test_cada_afirmacion_citada(self):
        self.assertEqual(len(self.b["lecturas"]), 12)
        self.assertEqual(self.b["m1_brazo_R"], 1.0)

    def test_sin_alertas_en_el_caso_normal(self):
        self.assertEqual(self.b["alertas"], [])


class TestEstadosEnLaVista(unittest.TestCase):
    def test_no_disponible_sin_previo_no_es_cero(self):
        g = google()
        g.fallos["web-b.example"] = (403, None)
        b = board_de(g)
        k = b["sitios"][1]["kpis"]["visibilidad"]
        self.assertEqual(k["estado"], tri_estado.NO_DISPONIBLE)
        self.assertIsNone(k["valor"])
        self.assertEqual(lectura(b, "web-b", "visibilidad")["texto"], "Search Console no disponible.")

    def test_no_disponible_con_previo_usa_el_ultimo_bueno_marcado(self):
        salida = tempfile.mkdtemp()
        corre(google(), salida=salida)
        g = google()
        g.fallos["web-b.example"] = (403, None)
        from datetime import datetime, timezone
        corre(g, salida=salida, ahora=datetime(2026, 12, 11, 5, 0, tzinfo=timezone.utc))
        b = orq.board_completo(Path(salida) / "actual")
        s = b["sitios"][1]
        self.assertTrue(s["s1"]["desactualizado"])
        self.assertEqual(s["s1"]["capturedAt"], "2026-12-10T05:00:00Z")
        self.assertEqual(s["kpis"]["visibilidad"]["impresiones"], 400)


class TestG5SinCaidaFalsa(unittest.TestCase):
    def test_corte_configurado_no_dispara_caida(self):
        g = google()
        g.ga4_tras_corte.add("properties/100000001")
        cfg = fx.config()
        cfg["sitios"][0]["s2_medido_hasta"] = "2026-10-31"
        b = board_de(g, cfg)
        self.assertEqual(b["alertas"], [])
        self.assertEqual(lectura(b, "web-a", "contacto")["texto"],
                         "Sin serie desde el 2026-10-31: cambio de medición, no de negocio.")

    def test_sin_corte_configurado_la_serie_vacia_es_caida_del_100(self):
        # Contraste: sin `s2_medido_hasta`, el corte parece un hundimiento del negocio.
        g = google()
        g.ga4_tras_corte.add("properties/100000001")
        b = board_de(g)
        self.assertEqual([(a["sitio"], a["senal"], a["variacion"]) for a in b["alertas"]],
                         [("web-a", "S2", -1.0)])


class TestG3ListaRoja(unittest.TestCase):
    def test_termino_prohibido_es_rojo_y_no_publica(self):
        cfg = fx.config()
        cfg["sitios"][0]["servicios"]["proyecto-secreto-x"] = ["/pagina-suelta-x/"]
        _, _, salida = corre(google(), cfg)
        codigo, r = orq.publica_board(salida / "actual", LISTA)
        self.assertEqual(codigo, orq.G3_ROJO)
        self.assertEqual(r["patrones"], ["1"])
        self.assertFalse((salida / "actual" / "board-web.json").exists())
        self.assertNotIn("proyecto-secreto-x", (salida / "actual" / "g3-rojo.json").read_text())

    def test_correo_es_rojo(self):
        cfg = fx.config()
        cfg["sitios"][1]["s2_nota"] = "escribir a persona@example.org"
        _, _, salida = corre(google(), cfg)
        codigo, r = orq.publica_board(salida / "actual", LISTA)
        self.assertEqual((codigo, r["patrones"]), (orq.G3_ROJO, ["correo"]))

    def test_lista_ausente_o_vacia_es_rojo(self):
        _, _, salida = corre(google())
        for ruta in ("/no/existe/lista.txt", lista()):
            codigo, _ = orq.publica_board(salida / "actual", ruta)
            self.assertEqual(codigo, orq.G3_ROJO, ruta)

    def test_simetrico_no_aprieta_de_mas(self):
        patrones = lista_roja.carga(LISTA)
        self.assertEqual(lista_roja.barre("proportione birdrisk pilots web-a Perú", patrones), [])
        _, _, salida = corre(google())
        codigo, r = orq.publica_board(salida / "actual", LISTA)
        self.assertEqual((codigo, r["g3"]), (0, "verde"))
        self.assertTrue((salida / "actual" / "board-web.json").exists())

    def test_orquestador_devuelve_6_con_g3_rojo(self):
        cfg = fx.config()
        cfg["sitios"][2]["s2_razon_na"] = "cliente-oculto"
        g = google()
        from provisio.l1_ingesta import captura_web as cw
        codigo, meta = orq.corre(cfg, cw.Cliente(g, "t", g.texto), tempfile.mkdtemp(), LISTA,
                                 ahora=AHORA)
        self.assertEqual(codigo, orq.G3_ROJO)


if __name__ == "__main__":
    unittest.main()
