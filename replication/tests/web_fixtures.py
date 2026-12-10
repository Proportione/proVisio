"""Google sintético para los tests del Caso D en vivo. Ningún dato real.

`FakeGoogle` imita las respuestas de la Admin API y la Data API de GA4, de Search
Console y de las fichas públicas de las tiendas. Cada test puede cambiar lo que ve la
cuenta (G1), forzar fallos por URL (G2) o vaciar la serie de GA4 tras un corte (G5).
"""

import copy
import json
from urllib.parse import unquote

CONFIG = {
    "ventana_dias": 28,
    "retraso_dias": 3,
    "sitios": [
        {"id": "web-a", "dominio": "web-a.example", "gsc": "sc-domain:web-a.example",
         "ga4": "properties/100000001", "s2_umbral_traza": 30,
         "marca": ["web-a"], "eventos_contacto": ["generate_lead", "formulario_envio"],
         "servicios": {"Consultoría": ["/consultoria/"], "Formación": ["/formacion/"]}},
        {"id": "web-b", "dominio": "web-b.example", "gsc": "https://web-b.example/",
         "ga4": "properties/100000002", "s2_umbral_traza": 30,
         "s2_nota": "GA4 solo cuenta a quien acepta cookies",
         "marca": ["web-b"], "eventos_contacto": ["generate_lead"]},
        {"id": "web-c", "dominio": "web-c.example", "gsc": "sc-domain:web-c.example",
         "ga4": None, "s2_razon_na": "sin GA4 por diseño (analítica sin cookies)",
         "marca": ["web-c"],
         "tiendas": {"app_store": "1000000001", "google_play": "com.example.webc"}},
    ],
}


def fila(keys, clicks, impressions, position=10.0):
    return {"keys": keys, "clicks": clicks, "impressions": impressions,
            "ctr": (clicks / impressions) if impressions else 0, "position": position}


GSC = {
    "sc-domain:web-a.example": {
        "total": [fila([], 120, 9000, 21.4)],
        "total_previa": [fila([], 100, 8000, 23.0)],
        "country": [fila(["esp"], 50, 6000), fila(["per"], 30, 700), fila(["mex"], 20, 900),
                    fila(["usa"], 10, 800), fila(["prt"], 10, 600),
                    fila(["and"], 2, 10)],  # CTR alto con volumen ínfimo: ruido
        "page": [fila(["https://web-a.example/consultoria/migracion/"], 60, 3000),
                 fila(["https://web-a.example/consultoria/datos/"], 20, 1000),
                 fila(["https://web-a.example/formacion/curso-1/"], 15, 2000),
                 fila(["https://web-a.example/pagina-suelta-x/"], 25, 3000)],
        "query": [fila(["web-a consultoria"], 40, 300), fila(["consulta-secreta"], 5, 900),
                  fila(["proyecto profesional"], 10, 2000)],
    },
    "https://web-b.example/": {
        "total": [fila([], 3, 400, 35.0)], "total_previa": [fila([], 2, 350, 38.0)],
        "country": [fila(["prt"], 3, 300), fila(["esp"], 0, 100)],
        "page": [fila(["https://web-b.example/"], 3, 400)],
        "query": [fila(["web-b"], 2, 20)],
    },
    "sc-domain:web-c.example": {
        "total": [fila([], 9, 1500, 18.0)], "total_previa": [fila([], 4, 900, 20.0)],
        "country": [fila(["usa"], 5, 800), fila(["gbr"], 4, 700)],
        "page": [fila(["https://web-c.example/"], 9, 1500)],
        "query": [fila(["web-c app"], 6, 200), fila(["bird strike risk"], 3, 600)],
    },
}

GA4 = {
    "properties/100000001": {"sesiones": (950, 1000), "eventos_clave": 4,
                             "contacto": {"generate_lead": 3}},
    "properties/100000002": {"sesiones": (11, 6), "eventos_clave": 1,
                             "contacto": {"generate_lead": 1}},
}

ITUNES = {"resultCount": 1, "results": [{"trackName": "App C", "averageUserRating": 0,
                                         "userRatingCount": 0, "version": "1.3.1"}]}
PLAY_HTML = ('<html><script type="application/ld+json" nonce="x">'
             '{"@type":"SoftwareApplication","name":"App C"}</script>'
             '<div>[["1.1.0"]]</div></html>')


class FakeGoogle:
    def __init__(self):
        self.ga4_visibles = set(GA4)
        self.gsc_visibles = set(GSC)
        self.fallos = {}          # subcadena de URL -> (estado, cuerpo)
        self.ga4_sin_filas = set()  # propiedades cuya serie está vacía (p. ej., tras un corte)
        self.ga4_tras_corte = set()  # la ventana actual vacía y la previa con datos
        self.peticiones = []

    # transporte JSON: (metodo, url, cuerpo, token) -> (estado, json)
    def __call__(self, metodo, url, cuerpo, token):
        self.peticiones.append((metodo, url, copy.deepcopy(cuerpo)))
        for sub, resp in self.fallos.items():
            if sub in url:
                return resp
        if "accountSummaries" in url:
            return 200, {"accountSummaries": [{"propertySummaries": [
                {"property": p} for p in sorted(self.ga4_visibles)]}]}
        if url.endswith("/sites"):
            return 200, {"siteEntry": [{"siteUrl": s, "permissionLevel": "siteRestrictedUser"}
                                       for s in sorted(self.gsc_visibles)]}
        if "searchAnalytics" in url:
            sitio = unquote(url.split("/sites/")[1].split("/")[0])
            datos = GSC[sitio]
            dims = cuerpo["dimensions"]
            if dims:
                filas = datos[dims[0]]
            else:
                previa = any(cuerpo["startDate"] == r for r in self._previas)
                filas = datos["total_previa" if previa else "total"]
            return 200, {"rows": copy.deepcopy(filas), "responseAggregationType": "byProperty"}
        if ":runReport" in url:
            prop = url.split("/v1beta/")[1].split(":")[0]
            base = {"kind": "analyticsData#runReport", "metricHeaders": [],
                    "propertyQuota": {"tokensPerDay": {"consumed": 12, "remaining": 199988}}}
            if prop in self.ga4_sin_filas:
                return 200, base
            g = GA4[prop]
            if cuerpo.get("dimensions"):
                if prop in self.ga4_tras_corte:
                    return 200, base
                base["rows"] = [{"dimensionValues": [{"value": k}],
                                 "metricValues": [{"value": str(v)}]}
                                for k, v in g["contacto"].items()]
            elif prop in self.ga4_tras_corte:
                base["rows"] = [{"dimensionValues": [{"value": "date_range_1"}],
                                 "metricValues": [{"value": str(g["sesiones"][1])}, {"value": "0"}]}]
            else:
                base["rows"] = [
                    {"dimensionValues": [{"value": "date_range_0"}],
                     "metricValues": [{"value": str(g["sesiones"][0])},
                                      {"value": str(g["eventos_clave"])}]},
                    {"dimensionValues": [{"value": "date_range_1"}],
                     "metricValues": [{"value": str(g["sesiones"][1])}, {"value": "0"}]}]
            return 200, base
        if "itunes.apple.com" in url:
            return 200, copy.deepcopy(ITUNES)
        return 404, None

    # transporte de texto (fichas de tiendas)
    def texto(self, url):
        for sub, resp in self.fallos.items():
            if sub in url:
                return resp
        if "play.google.com" in url:
            return 200, PLAY_HTML
        return 404, None

    _previas = ()


def config():
    return json.loads(json.dumps(CONFIG))


def genera_snapshot(salida, ahora=None):
    """Escribe en `salida` un snapshot sintético completo (para la demo y las capturas
    de pantalla sin credenciales). Devuelve el código de la captura."""
    from datetime import datetime, timezone
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from provisio.l1_ingesta import captura_web as cw
    g = FakeGoogle()
    ahora = ahora or datetime.now(timezone.utc).replace(microsecond=0)
    _, previa = cw.ventanas(ahora.date(), 28, 3)
    g._previas = (previa["inicio"],)
    codigo, _ = cw.captura(config(), cw.Cliente(g, "token-falso", g.texto), salida, ahora=ahora)
    return codigo


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 2:
        sys.exit("uso: python3 tests/web_fixtures.py <directorio de salida>")
    sys.exit(genera_snapshot(sys.argv[1]))
