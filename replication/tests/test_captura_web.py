"""Captura en vivo del Caso D (tres webs): verjas G1, G2 y G5 sobre un Google sintético.

Cada verja tiene un test que la pone en rojo y su simétrico (que no apriete de más).
"""

import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from provisio.l1_ingesta import captura_web as cw
from provisio.l2_normalizacion import tri_estado
import web_fixtures as fx

AHORA = datetime(2026, 12, 10, 5, 0, tzinfo=timezone.utc)


def google():
    g = fx.FakeGoogle()
    _, previa = cw.ventanas(AHORA.date(), 28, 3)
    g._previas = (previa["inicio"],)
    return g


def corre(g, cfg=None, salida=None, ahora=AHORA):
    salida = salida or tempfile.mkdtemp()
    cli = cw.Cliente(g, "token-falso", g.texto)
    codigo, meta = cw.captura(cfg or fx.config(), cli, salida, ahora=ahora)
    return codigo, meta, Path(salida)


def lee(salida, sitio, fichero):
    return json.loads((salida / "actual" / sitio / fichero).read_text(encoding="utf-8"))


class TestG1IdentidadLimpia(unittest.TestCase):
    def test_conjunto_exacto_es_verde(self):
        codigo, meta, salida = corre(google())
        self.assertEqual(codigo, cw.OK, meta)
        self.assertTrue((salida / "actual" / "captura.json").exists())

    def test_una_propiedad_de_mas_es_rojo_y_no_escribe(self):
        g = google()
        g.ga4_visibles.add("properties/999999999")
        codigo, meta, salida = corre(g)
        self.assertEqual(codigo, cw.G1_ROJO)
        self.assertEqual(meta["g1"]["ga4_de_mas"], 1)
        self.assertEqual(list(salida.iterdir()), [])
        self.assertFalse(any("searchAnalytics" in u for _, u, _ in g.peticiones))

    def test_un_sitio_de_menos_es_rojo(self):
        g = google()
        g.gsc_visibles.discard("https://web-b.example/")
        codigo, meta, _ = corre(g)
        self.assertEqual(codigo, cw.G1_ROJO)
        self.assertEqual(meta["g1"]["gsc_faltan"], 1)

    def test_error_al_enumerar_es_rojo(self):
        g = google()
        g.fallos["accountSummaries"] = (403, {"error": {"code": 403}})
        codigo, meta, _ = corre(g)
        self.assertEqual(codigo, cw.G1_ROJO)
        self.assertIn("no se pudo enumerar", meta["g1"])


class TestG2EstadosDelDato(unittest.TestCase):
    def test_403_es_no_disponible_nunca_cero(self):
        g = google()
        g.fallos["web-b.example"] = (403, {"error": {"code": 403}})
        codigo, meta, salida = corre(g)
        self.assertEqual(codigo, cw.PARCIAL)
        s1 = lee(salida, "web-b", "s1-search-console.json")
        self.assertEqual(s1["estado"], tri_estado.NO_DISPONIBLE)
        self.assertIsNone(s1["valor"])
        self.assertNotIn("totales", s1)
        self.assertTrue(any("web-b" in e for e in meta["errores"]))

    def test_timeout_y_vacio_son_no_disponible(self):
        for resp in [(0, None), (200, None), (200, {})]:
            g = google()
            g.fallos["web-c.example/searchAnalytics"] = resp
            codigo, _, salida = corre(g)
            self.assertEqual(codigo, cw.PARCIAL, resp)
            self.assertEqual(lee(salida, "web-c", "s1-search-console.json")["estado"],
                             tri_estado.NO_DISPONIBLE, resp)

    def test_fallo_conserva_el_ultimo_bueno_desactualizado(self):
        salida = tempfile.mkdtemp()
        corre(google(), salida=salida)
        g = google()
        g.fallos["100000001:runReport"] = (403, None)
        corre(g, salida=salida, ahora=datetime(2026, 12, 11, 5, 0, tzinfo=timezone.utc))
        s2 = lee(Path(salida), "web-a", "s2-ga4.json")
        self.assertEqual(s2["estado"], tri_estado.NO_DISPONIBLE)
        self.assertTrue(s2["ultimo_bueno"]["desactualizado"])
        self.assertEqual(s2["ultimo_bueno"]["sesiones"], 950)
        self.assertEqual(s2["ultimo_bueno"]["capturedAt"], "2026-12-10T05:00:00Z")

    def test_respuesta_valida_sin_filas_es_cero_real(self):
        # Simétrico de G2: una serie vacía en GA4 NO es «no disponible».
        g = google()
        g.ga4_sin_filas.add("properties/100000001")
        codigo, _, salida = corre(g)
        self.assertEqual(codigo, cw.OK)
        s2 = lee(salida, "web-a", "s2-ga4.json")
        self.assertEqual(s2["sesiones"], 0)
        self.assertNotEqual(s2["estado"], tri_estado.NO_DISPONIBLE)

    def test_sin_ga4_es_na_estructural(self):
        _, _, salida = corre(google())
        s2 = lee(salida, "web-c", "s2-ga4.json")
        self.assertEqual(s2["estado"], tri_estado.NA_ESTRUCTURAL)
        self.assertIsNone(s2["valor"])
        self.assertIn("sin GA4", s2["razon"])

    def test_pocas_sesiones_son_traza(self):
        _, _, salida = corre(google())
        self.assertEqual(lee(salida, "web-b", "s2-ga4.json")["estado"], tri_estado.TRAZA)
        self.assertEqual(lee(salida, "web-a", "s2-ga4.json")["estado"], tri_estado.VALOR)


class TestG5CorteDeMedicion(unittest.TestCase):
    def _cfg(self, hasta):
        cfg = fx.config()
        cfg["sitios"][0]["s2_medido_hasta"] = hasta
        return cfg

    def test_corte_antes_de_la_ventana_es_no_medido(self):
        g = google()
        g.ga4_sin_filas.add("properties/100000001")
        _, _, salida = corre(g, self._cfg("2026-10-31"))
        s2 = lee(salida, "web-a", "s2-ga4.json")
        self.assertEqual(s2["estado"], tri_estado.NO_MEDIDO)
        self.assertIsNone(s2["valor"])
        self.assertEqual(s2["desde"], "2026-10-31")
        self.assertFalse(any("100000001:runReport" in u for _, u, _ in g.peticiones))

    def test_corte_dentro_de_la_ventana_recorta(self):
        g = google()
        _, _, salida = corre(g, self._cfg("2026-11-30"))
        s2 = lee(salida, "web-a", "s2-ga4.json")
        self.assertEqual(s2["ventana"]["fin"], "2026-11-30")
        self.assertEqual(s2["dias_medidos"], 21)
        pedido = [c for _, u, c in g.peticiones if "100000001:runReport" in u][0]
        self.assertEqual(pedido["dateRanges"][0]["endDate"], "2026-11-30")

    def test_sin_corte_la_serie_vacia_es_cero(self):
        # Sin `s2_medido_hasta`, una serie vacía tras el corte se leería como 0:
        # justo lo que G5 evita. Este test fija ese comportamiento como contraste.
        g = google()
        g.ga4_sin_filas.add("properties/100000001")
        _, _, salida = corre(g)
        self.assertEqual(lee(salida, "web-a", "s2-ga4.json")["sesiones"], 0)

    def test_antes_del_corte_sigue_siendo_valor(self):
        _, _, salida = corre(google(), self._cfg("2027-03-01"))
        s2 = lee(salida, "web-a", "s2-ga4.json")
        self.assertEqual(s2["estado"], tri_estado.VALOR)
        self.assertEqual(s2["sesiones"], 950)


def cumple(expr, sesion):
    """Evalúa una FilterExpression de GA4 (orGroup, andGroup, notExpression, inListFilter)."""
    if "orGroup" in expr:
        return any(cumple(e, sesion) for e in expr["orGroup"]["expressions"])
    if "andGroup" in expr:
        return all(cumple(e, sesion) for e in expr["andGroup"]["expressions"])
    if "notExpression" in expr:
        return not cumple(expr["notExpression"], sesion)
    f = expr["filter"]
    return sesion[f["fieldName"]] in f["inListFilter"]["values"]


# (país, canal): casos del análisis de rebote del 21-dic.
PERSONAS = [("ES", "Direct"), ("PT", "Direct"), ("ES", "Referral"), ("ES", "Unassigned"), ("PT", "Email"),
            ("US", "Organic Search"), ("MX", "Organic Search"), ("SG", "Organic Social"), ("US", "Email"),
            ("UA", "AI Assistant")]
ROBOTS = [("SG", "Direct"), ("US", "Direct"), ("CN", "Direct"), ("US", "Referral"), ("SG", "Referral"),
          ("(not set)", "Unassigned"), ("(not set)", "Direct"), ("BR", "Direct")]


class TestG6SinRobots(unittest.TestCase):
    def cuenta(self, pais, canal):
        return cumple(cw.FILTRO_SIN_ROBOTS, {"countryId": pais, "sessionDefaultChannelGroup": canal})

    def test_los_robots_se_descartan(self):
        for caso in ROBOTS:
            self.assertFalse(self.cuenta(*caso), caso)

    def test_una_sesion_real_no_se_descarta(self):
        for caso in PERSONAS:
            self.assertTrue(self.cuenta(*caso), caso)

    def _sesiones(self, g):
        return [c for m, u, c in g.peticiones
                if "100000001:runReport" in u and not c.get("dimensions")]

    def test_con_la_clave_las_dos_ventanas_van_filtradas(self):
        cfg = fx.config()
        cfg["sitios"][0]["s2_sin_robots"] = True
        g = google()
        _, _, salida = corre(g, cfg)
        (cuerpo,) = self._sesiones(g)
        self.assertEqual(cuerpo["dimensionFilter"], cw.FILTRO_SIN_ROBOTS)
        self.assertEqual(len(cuerpo["dateRanges"]), 2)
        self.assertIs(lee(salida, "web-a", "s2-ga4.json")["sin_robots"], True)

    def test_sin_la_clave_no_se_filtra(self):
        g = google()
        _, _, salida = corre(g)
        (cuerpo,) = self._sesiones(g)
        self.assertNotIn("dimensionFilter", cuerpo)
        self.assertIs(lee(salida, "web-a", "s2-ga4.json")["sin_robots"], False)


class TestAgregadosYTiendas(unittest.TestCase):
    def setUp(self):
        self.codigo, self.meta, self.salida = corre(google())

    def test_s1_agregados(self):
        s1 = lee(self.salida, "web-a", "s1-search-console.json")
        self.assertEqual(s1["totales"]["clicks"], 120)
        self.assertEqual(s1["totales_previa"]["impressions"], 8000)
        self.assertEqual(s1["marca"]["impressions"], 300)
        self.assertEqual(s1["marca"]["cobertura_consultas"], round(3200 / 9000, 3))
        serv = {x["servicio"]: x for x in s1["servicios"]}
        self.assertEqual(serv["Consultoría"]["impressions"], 4000)
        self.assertEqual(serv["otras páginas"]["clicks"], 25)
        self.assertEqual(s1["paises"][0]["pais"], "esp")

    def test_ninguna_consulta_ni_url_suelta_sale_al_snapshot(self):
        todo = "".join(p.read_text(encoding="utf-8")
                       for p in (self.salida / "actual").rglob("*.json"))
        for prohibido in ("consulta-secreta", "pagina-suelta-x", "proyecto profesional",
                          "/consultoria/migracion/"):
            self.assertNotIn(prohibido, todo)

    def test_tiendas_sin_valoraciones_no_es_cero_estrellas(self):
        t = lee(self.salida, "web-c", "tiendas.json")
        self.assertEqual(t["app_store"]["valoraciones"], 0)
        self.assertEqual(t["app_store"]["nota"]["estado"], tri_estado.NA_ESTRUCTURAL)
        self.assertEqual(t["app_store"]["version"], "1.3.1")
        self.assertEqual(t["google_play"]["version"], "1.1.0")
        self.assertEqual(t["google_play"]["nota"]["estado"], tri_estado.NA_ESTRUCTURAL)

    def test_ficha_play_con_nota(self):
        html = ('<script type="application/ld+json">{"aggregateRating":'
                '{"ratingValue":"4.6","ratingCount":"12"}}</script>[["2.0.1"]]')
        p = cw.lee_ficha_play(html)
        self.assertEqual((p["valoraciones"], p["nota"]["valor"], p["version"]), (12, 4.6, "2.0.1"))

    def test_ficha_play_sin_jsonld_es_no_disponible(self):
        g = google()
        g.fallos["play.google.com"] = (200, "<html>cambiaron la ficha</html>")
        codigo, _, salida = corre(g)
        self.assertEqual(codigo, cw.PARCIAL)
        self.assertEqual(lee(salida, "web-c", "tiendas.json")["google_play"]["estado"],
                         tri_estado.NO_DISPONIBLE)

    def test_meta_cuenta_llamadas_y_cuota(self):
        self.assertEqual(self.meta["llamadas"]["gsc"], 1 + 3 * 5)
        self.assertEqual(self.meta["llamadas"]["ga4_data"], 4)
        self.assertEqual(self.meta["llamadas"]["ga4_admin"], 1)
        self.assertEqual(self.meta["cuota_ga4"]["consumidos_hoy"], 12)
        self.assertEqual(self.meta["ventana"], {"inicio": "2026-11-10", "fin": "2026-12-07"})


class TestConfig(unittest.TestCase):
    def test_ejemplo_versionado_es_valido(self):
        cfg = cw.carga_config(Path(__file__).resolve().parents[1] / "sitios.example.json")
        self.assertEqual(len(cfg["sitios"]), 3)

    def test_id_repetido_falla(self):
        cfg = fx.config()
        cfg["sitios"][1]["id"] = "web-a"
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(cfg, f)
        with self.assertRaises(ValueError):
            cw.carga_config(f.name)


if __name__ == "__main__":
    unittest.main()
