"""Captura en vivo de S1 (Search Console) y S2 (GA4) por web — Caso D ampliado.

Lee, con una cuenta de servicio de SOLO LECTURA, las webs que lista un fichero de
configuración NO versionado (ver `sitios.example.json`) y escribe un snapshot fechado:

    <salida>/<AAAA-MM-DDTHHMMSSZ>/captura.json
    <salida>/<AAAA-MM-DDTHHMMSSZ>/<sitio>/s1-search-console.json
    <salida>/<AAAA-MM-DDTHHMMSSZ>/<sitio>/s2-ga4.json
    <salida>/<AAAA-MM-DDTHHMMSSZ>/<sitio>/tiendas.json        (si el sitio tiene apps)
    <salida>/actual -> <AAAA-MM-DDTHHMMSSZ>                   (enlace al último)

El fichero es el contrato con la pantalla: la pantalla nunca llama a Google.

Solo se guardan AGREGADOS: totales, países, grupos de páginas por servicio y el peso
de la marca. Ninguna consulta de búsqueda ni URL suelta sale de este módulo.

Verjas de este módulo (cada una con su test y su mutación en `tests/test_captura_web.py`):

  G1 Identidad limpia — antes de capturar, enumera lo que ve la cuenta. Si no es
     EXACTAMENTE el conjunto de la configuración (ni más ni menos), sale con código 3
     y no escribe nada. Un error al enumerar también es código 3 (fallo cerrado).
  G2 Estados del dato — 403, timeout, respuesta vacía o malformada -> `no_disponible`
     (nunca 0) y se conserva el último dato bueno marcado `desactualizado`. Sitio sin
     GA4 -> `na_estructural`. Una respuesta válida sin filas sí es un 0 real.
  G5 Corte de medición — con `s2_medido_hasta`, la ventana de GA4 se recorta a esa
     fecha y, si empieza después, S2 es `no_medido`: no hay serie, no hay «caída».
  G6 Sin robots — con `s2_sin_robots: true`, las sesiones (las dos ventanas) se cuentan
     sin robots: se filtra en la consulta (`FILTRO_SIN_ROBOTS`), nunca en la propiedad.

Códigos de salida: 0 todo medido · 2 algún bloque no disponible (snapshot escrito,
con el último bueno) · 3 G1 · 4 configuración · 5 salida mayor que el tope.

Uso:  python3 -m provisio.l1_ingesta.captura_web --sitios sitios.json \
          --clave /etc/provisio-web/sa.json --salida /var/lib/provisio-web/snapshots
"""

import argparse
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from ..l2_normalizacion import tri_estado
from . import _google

GSC = "https://searchconsole.googleapis.com/webmasters/v3"
GA4_DATA = "https://analyticsdata.googleapis.com/v1beta"
GA4_ADMIN = "https://analyticsadmin.googleapis.com/v1beta"
ITUNES = "https://itunes.apple.com/lookup?id={id}&country={pais}"
PLAY = "https://play.google.com/store/apps/details?id={id}&hl=es&gl=ES"

TOPE_SALIDA_BYTES = 2 * 1024 * 1024
TOP_PAISES = 10
OK, PARCIAL, G1_ROJO, CONFIG_MAL, SALIDA_GRANDE = 0, 2, 3, 4, 5


# Robot (22-dic-2026): sesión sin origen humano (Direct, Referral o Unassigned) desde fuera
# de España y Portugal, incluido el país «(not set)». Todo lo demás es persona: España y
# Portugal por cualquier canal, y desde cualquier país quien llega por buscador, correo,
# red social o asistente de IA. Es el mismo criterio que el resto de la medición de las webs.
CANALES_SIN_ORIGEN = ["Direct", "Referral", "Unassigned"]
PAISES_MERCADO = ["ES", "PT"]
FILTRO_SIN_ROBOTS = {"orGroup": {"expressions": [
    {"filter": {"fieldName": "countryId", "inListFilter": {"values": PAISES_MERCADO}}},
    {"notExpression": {"filter": {"fieldName": "sessionDefaultChannelGroup",
                                  "inListFilter": {"values": CANALES_SIN_ORIGEN}}}},
]}}


class NoDisponible(Exception):
    """La API no dio una respuesta válida. Nunca se convierte en 0."""


# ── configuración ────────────────────────────────────────────────────────────

def carga_config(ruta):
    with open(ruta, encoding="utf-8") as f:
        cfg = json.load(f)
    ids = [s["id"] for s in cfg["sitios"]]
    if len(ids) != len(set(ids)) or not ids:
        raise ValueError("ids de sitio vacíos o repetidos")
    for s in cfg["sitios"]:
        if not s.get("gsc"):
            raise ValueError("sitio %s sin propiedad de Search Console" % s["id"])
        if not re.fullmatch(r"[a-z0-9-]+", s["id"]):
            raise ValueError("id de sitio no válido: %r" % s["id"])
    return cfg


def ventanas(hoy, dias, retraso):
    """Ventana actual [inicio, fin] y la previa de la misma longitud (fechas ISO)."""
    fin = hoy - timedelta(days=retraso)
    inicio = fin - timedelta(days=dias - 1)
    previa_fin = inicio - timedelta(days=1)
    previa_inicio = previa_fin - timedelta(days=dias - 1)
    return ({"inicio": inicio.isoformat(), "fin": fin.isoformat()},
            {"inicio": previa_inicio.isoformat(), "fin": previa_fin.isoformat()})


# ── llamadas con contabilidad ───────────────────────────────────────────────

class Cliente:
    """Envuelve el transporte: cuenta llamadas por API y valida la forma de la respuesta."""

    def __init__(self, http, token, http_texto=None):
        self.http, self.token, self.http_texto = http, token, http_texto
        self.llamadas = {}
        self.cuota_ga4 = {}

    def _cuenta(self, api):
        self.llamadas[api] = self.llamadas.get(api, 0) + 1

    def json(self, api, metodo, url, cuerpo=None, forma=None, publica=False):
        self._cuenta(api)
        estado, datos = self.http(metodo, url, cuerpo, None if publica else self.token)
        if estado != 200 or not isinstance(datos, dict):
            raise NoDisponible("%s HTTP %s" % (api, estado or "sin respuesta"))
        if forma and not forma(datos):
            raise NoDisponible("%s respuesta sin la forma esperada" % api)
        return datos

    def texto(self, api, url):
        self._cuenta(api)
        estado, texto = self.http_texto(url)
        if estado != 200 or not texto:
            raise NoDisponible("%s HTTP %s" % (api, estado or "sin respuesta"))
        return texto


# ── G1: identidad limpia ─────────────────────────────────────────────────────

def enumera_visible(cli):
    """Conjuntos {propiedades GA4} y {sitios GSC} que ve la cuenta. Lanza si falla."""
    ga4, pagina = set(), ""
    while True:
        url = GA4_ADMIN + "/accountSummaries?pageSize=200" + (
            "&pageToken=" + quote(pagina) if pagina else "")
        d = cli.json("ga4_admin", "GET", url)
        for cuenta in d.get("accountSummaries", []):
            for p in cuenta.get("propertySummaries", []):
                ga4.add(p["property"])
        pagina = d.get("nextPageToken")
        if not pagina:
            break
    d = cli.json("gsc", "GET", GSC + "/sites")
    gsc = {s["siteUrl"] for s in d.get("siteEntry", [])}
    return ga4, gsc


def verja_g1(cli, cfg):
    """(True, detalle) si lo visible es exactamente lo configurado. Fallo cerrado."""
    esperado_ga4 = {s["ga4"] for s in cfg["sitios"] if s.get("ga4")}
    esperado_gsc = {s["gsc"] for s in cfg["sitios"]}
    try:
        ga4, gsc = enumera_visible(cli)
    except (NoDisponible, KeyError) as e:
        return False, "no se pudo enumerar: %s" % e
    detalle = {
        "ga4_de_mas": len(ga4 - esperado_ga4), "ga4_faltan": len(esperado_ga4 - ga4),
        "gsc_de_mas": len(gsc - esperado_gsc), "gsc_faltan": len(esperado_gsc - gsc),
    }
    return not any(detalle.values()), detalle


# ── S1: Search Console, solo agregados ──────────────────────────────────────

def _gsc_es_respuesta(d):
    return "responseAggregationType" in d or "rows" in d


def _gsc(cli, sitio, ventana, dimensiones=(), filas=25000):
    cuerpo = {"startDate": ventana["inicio"], "endDate": ventana["fin"],
              "dimensions": list(dimensiones), "rowLimit": filas, "dataState": "final"}
    url = GSC + "/sites/" + quote(sitio, safe="") + "/searchAnalytics/query"
    return cli.json("gsc", "POST", url, cuerpo, forma=_gsc_es_respuesta).get("rows", [])


def _totales(filas):
    """Una respuesta válida sin filas es un 0 real (no hubo impresiones)."""
    if not filas:
        return {"clicks": 0, "impressions": 0, "ctr": None, "position": None}
    f = filas[0]
    return {"clicks": int(f["clicks"]), "impressions": int(f["impressions"]),
            "ctr": round(f["ctr"], 4), "position": round(f["position"], 1)}


def _agrupa(filas, clave):
    out = {}
    for f in filas:
        k = clave(f["keys"][0])
        a = out.setdefault(k, {"clicks": 0, "impressions": 0})
        a["clicks"] += int(f["clicks"])
        a["impressions"] += int(f["impressions"])
    return out


def _servicio_de(url, servicios):
    ruta = re.sub(r"^https?://[^/]+", "", url) or "/"
    for nombre, prefijos in servicios.items():
        if any(ruta.startswith(p) for p in prefijos):
            return nombre
    return "otras páginas"


def captura_s1(cli, sitio, actual, previa):
    tot = _totales(_gsc(cli, sitio["gsc"], actual))
    tot_previa = _totales(_gsc(cli, sitio["gsc"], previa))
    paises = _agrupa(_gsc(cli, sitio["gsc"], actual, ["country"]), lambda k: k)
    orden = sorted(paises.items(), key=lambda kv: (-kv[1]["impressions"], kv[0]))
    top = [dict(pais=k, **v) for k, v in orden[:TOP_PAISES]]
    resto = orden[TOP_PAISES:]
    if resto:
        top.append({"pais": "otros",
                    "clicks": sum(v["clicks"] for _, v in resto),
                    "impressions": sum(v["impressions"] for _, v in resto)})
    servicios = sitio.get("servicios", {})
    por_servicio = _agrupa(_gsc(cli, sitio["gsc"], actual, ["page"]),
                           lambda u: _servicio_de(u, servicios))
    marca = [t.lower() for t in sitio.get("marca", [])]
    consultas = _gsc(cli, sitio["gsc"], actual, ["query"])
    con_marca = [f for f in consultas if any(t in f["keys"][0].lower() for t in marca)]
    return {
        "esquema": "web-v1", "fuente": "Search Console", "estado": tri_estado.VALOR,
        "ventana": actual, "ventana_previa": previa,
        "totales": tot, "totales_previa": tot_previa,
        "paises": top,
        "servicios": [dict(servicio=k, **v) for k, v in sorted(
            por_servicio.items(), key=lambda kv: (-kv[1]["impressions"], kv[0]))],
        "marca": {
            "terminos": len(marca),
            "clicks": sum(int(f["clicks"]) for f in con_marca),
            "impressions": sum(int(f["impressions"]) for f in con_marca),
            # Search Console oculta las consultas poco frecuentes: la suma por consulta
            # no llega al total. Se declara cuánto del total cubren las consultas visibles.
            "cobertura_consultas": (round(sum(int(f["impressions"]) for f in consultas)
                                          / tot["impressions"], 3)
                                    if tot["impressions"] else None),
        },
    }


# ── S2: GA4 (o su ausencia) ─────────────────────────────────────────────────

def _ga4_es_respuesta(d):
    return d.get("kind") == "analyticsData#runReport"


def _metricas(d, n):
    """Suma por rango de fechas. Sin filas en un rango = 0 real (no hubo actividad)."""
    por_rango = {}
    for fila in d.get("rows", []):
        rango = next((v["value"] for v in fila.get("dimensionValues", [])
                      if v["value"].startswith("date_range_")), "date_range_0")
        vals = [float(m["value"]) for m in fila["metricValues"]]
        acc = por_rango.setdefault(rango, [0.0] * n)
        por_rango[rango] = [a + v for a, v in zip(acc, vals)]
    return por_rango


def _anota_cuota(cli, d):
    q = d.get("propertyQuota", {}).get("tokensPerDay")
    if q:
        cli.cuota_ga4 = {"consumidos_hoy": q.get("consumed"), "restantes_hoy": q.get("remaining")}


def captura_s2(cli, sitio, actual, previa):
    if not sitio.get("ga4"):
        return dict(tri_estado.na_estructural(
            sitio.get("s2_razon_na", "sin GA4 por diseño")), esquema="web-v1", fuente="GA4")
    hasta = sitio.get("s2_medido_hasta")
    if hasta and hasta < actual["inicio"]:
        return dict(tri_estado.no_medido(
            "la web dejó de enviar visitas a GA4 (cambio de medición)", hasta),
            esquema="web-v1", fuente="GA4", ventana=actual)
    ventana = dict(actual)
    if hasta and hasta < actual["fin"]:
        ventana["fin"] = hasta
    url = GA4_DATA + "/" + sitio["ga4"] + ":runReport"
    sin_robots = bool(sitio.get("s2_sin_robots"))
    cuerpo = {
        "dateRanges": [{"startDate": ventana["inicio"], "endDate": ventana["fin"]},
                       {"startDate": previa["inicio"], "endDate": previa["fin"]}],
        "metrics": [{"name": "sessions"}, {"name": "keyEvents"}],
        "returnPropertyQuota": True,
    }
    if sin_robots:
        cuerpo["dimensionFilter"] = FILTRO_SIN_ROBOTS
    d = cli.json("ga4_data", "POST", url, cuerpo, forma=_ga4_es_respuesta)
    _anota_cuota(cli, d)
    m = _metricas(d, 2)
    ses, clave = m.get("date_range_0", [0.0, 0.0])
    ses_previa, _ = m.get("date_range_1", [0.0, 0.0])
    eventos = sitio.get("eventos_contacto", [])
    contacto = {}
    if eventos:
        d = cli.json("ga4_data", "POST", url, {
            "dateRanges": [{"startDate": ventana["inicio"], "endDate": ventana["fin"]}],
            "dimensions": [{"name": "eventName"}],
            "metrics": [{"name": "eventCount"}],
            "dimensionFilter": {"filter": {"fieldName": "eventName",
                                           "inListFilter": {"values": eventos}}},
            "returnPropertyQuota": True,
        }, forma=_ga4_es_respuesta)
        _anota_cuota(cli, d)
        contacto = {e: 0 for e in eventos}
        for fila in d.get("rows", []):
            contacto[fila["dimensionValues"][0]["value"]] = int(float(fila["metricValues"][0]["value"]))
    sesiones = tri_estado.traza(int(ses), sitio.get("s2_umbral_traza", 0))
    return {
        "esquema": "web-v1", "fuente": "GA4", "estado": sesiones["estado"],
        "ventana": ventana, "ventana_previa": previa,
        "dias_medidos": (date.fromisoformat(ventana["fin"])
                         - date.fromisoformat(ventana["inicio"])).days + 1,
        "medido_hasta": hasta,
        "sesiones": int(ses), "sesiones_previa": int(ses_previa), "sin_robots": sin_robots,
        "umbral_traza": sesiones["umbral"],
        "eventos_clave": int(clave),
        "contacto": contacto,
        "nota": sitio.get("s2_nota"),
    }


# ── Tiendas de apps: solo la ficha pública ──────────────────────────────────

def _nota(valor, n):
    """Con 0 valoraciones no hay nota: N/A estructural, no 0 estrellas."""
    if not n:
        return tri_estado.na_estructural("sin valoraciones todavía")
    return {"estado": tri_estado.VALOR, "valor": round(float(valor), 2)}


def captura_tiendas(cli, tiendas):
    out = {"esquema": "web-v1", "fuente": "fichas públicas de las tiendas"}
    if tiendas.get("app_store"):
        try:
            d = cli.json("app_store", "GET", ITUNES.format(
                id=quote(str(tiendas["app_store"])), pais=tiendas.get("pais", "es")),
                forma=lambda d: d.get("resultCount") == 1, publica=True)
            r = d["results"][0]
            n = int(r.get("userRatingCount") or 0)
            out["app_store"] = {"estado": tri_estado.VALOR, "valoraciones": n,
                                "nota": _nota(r.get("averageUserRating"), n),
                                "version": r.get("version")}
        except NoDisponible as e:
            out["app_store"] = tri_estado.no_disponible(str(e))
    if tiendas.get("google_play"):
        try:
            html = cli.texto("google_play", PLAY.format(id=quote(tiendas["google_play"])))
            out["google_play"] = lee_ficha_play(html)
        except NoDisponible as e:
            out["google_play"] = tri_estado.no_disponible(str(e))
    return out


def lee_ficha_play(html):
    """Nota, valoraciones y versión de la ficha pública de Google Play (JSON-LD).
    Si la ficha no trae JSON-LD, no se adivina: no disponible."""
    m = re.search(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise NoDisponible("google_play: la ficha no trae JSON-LD")
    try:
        ld = json.loads(m.group(1))
    except ValueError:
        raise NoDisponible("google_play: JSON-LD malformado")
    agg = ld.get("aggregateRating") or {}
    n = int(agg.get("ratingCount") or 0)
    v = re.search(r'\[\["(\d+(?:\.\d+){1,3})"\]\]', html)
    return {"estado": tri_estado.VALOR, "valoraciones": n,
            "nota": _nota(agg.get("ratingValue"), n),
            "version": v.group(1) if v else None}


# ── último dato bueno ───────────────────────────────────────────────────────

def ultimo_bueno(salida, sitio_id, fichero):
    """El bloque del snapshot anterior, si era un dato medido. None si no hay."""
    ruta = Path(salida) / "actual" / sitio_id / fichero
    try:
        with open(ruta, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if d.get("estado") in (tri_estado.NO_DISPONIBLE, None):
        return d.get("ultimo_bueno")
    return d


def _bloque(fn, salida, sitio_id, fichero, errores):
    try:
        return fn()
    except NoDisponible as e:
        errores.append("%s/%s: %s" % (sitio_id, fichero, e))
        b = tri_estado.no_disponible(str(e))
        previo = ultimo_bueno(salida, sitio_id, fichero)
        if previo:
            b["ultimo_bueno"] = dict(previo, desactualizado=True)
        b["esquema"] = "web-v1"
        return b


# ── orquestación ────────────────────────────────────────────────────────────

def _escribe(ruta, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1, sort_keys=True),
                   encoding="utf-8")
    os.replace(tmp, ruta)


def captura(cfg, cli, salida, ahora=None):
    """Una pasada completa. Devuelve (código, resumen)."""
    ahora = ahora or datetime.now(timezone.utc)
    t0 = time.monotonic()
    ok, g1 = verja_g1(cli, cfg)
    if not ok:
        return G1_ROJO, {"g1": g1}
    actual, previa = ventanas(ahora.date(), cfg.get("ventana_dias", 28),
                              cfg.get("retraso_dias", 3))
    sello = ahora.strftime("%Y-%m-%dT%H%M%SZ")
    destino = Path(salida) / sello
    errores, bloques = [], {}
    for s in cfg["sitios"]:
        bloques[(s["id"], "s1-search-console.json")] = _bloque(
            lambda: captura_s1(cli, s, actual, previa), salida, s["id"],
            "s1-search-console.json", errores)
        bloques[(s["id"], "s2-ga4.json")] = _bloque(
            lambda: captura_s2(cli, s, actual, previa), salida, s["id"],
            "s2-ga4.json", errores)
        if s.get("tiendas"):
            bloques[(s["id"], "tiendas.json")] = captura_tiendas(cli, s["tiendas"])
            for k, v in bloques[(s["id"], "tiendas.json")].items():
                if isinstance(v, dict) and v.get("estado") == tri_estado.NO_DISPONIBLE:
                    errores.append("%s/tiendas.%s: %s" % (s["id"], k, v["razon"]))
    capturado = ahora.strftime("%Y-%m-%dT%H:%M:%SZ")
    for (sid, fichero), b in bloques.items():
        b["capturedAt"] = capturado
        b["sitio"] = sid
    meta = {
        "esquema": "web-v1", "capturedAt": capturado, "ventana": actual,
        "ventana_previa": previa, "g1": g1,
        "sitios": [{"id": s["id"], "dominio": s.get("dominio", s["id"])}
                   for s in cfg["sitios"]],
        "llamadas": cli.llamadas, "cuota_ga4": cli.cuota_ga4,
        "errores": errores, "duracion_s": None,
    }
    tam = sum(len(json.dumps(b, ensure_ascii=False)) for b in bloques.values())
    if tam > TOPE_SALIDA_BYTES:
        return SALIDA_GRANDE, {"bytes": tam}
    for (sid, fichero), b in bloques.items():
        _escribe(destino / sid / fichero, b)
    meta["duracion_s"] = round(time.monotonic() - t0, 2)
    _escribe(destino / "captura.json", meta)
    enlace = Path(salida) / "actual"
    tmp = Path(salida) / ".actual.tmp"
    if tmp.is_symlink():
        tmp.unlink()
    os.symlink(sello, tmp)
    os.replace(tmp, enlace)
    return (PARCIAL if errores else OK), meta


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sitios", required=True, help="configuración no versionada (JSON)")
    ap.add_argument("--clave", required=True, help="clave de la cuenta de servicio")
    ap.add_argument("--salida", required=True, help="directorio de snapshots")
    a = ap.parse_args(argv)
    try:
        cfg = carga_config(a.sitios)
    except (OSError, ValueError, KeyError) as e:
        print("configuración no válida: %s" % e, file=sys.stderr)
        return CONFIG_MAL
    try:
        cuenta, token = _google.token_cuenta_servicio(a.clave)
    except Exception as e:  # sin token no hay captura: fallo cerrado
        print("no se pudo acuñar el token: %s" % e, file=sys.stderr)
        return G1_ROJO
    cli = Cliente(_google.http_json, token, _google.http_texto)
    codigo, resumen = captura(cfg, cli, a.salida)
    resumen = dict(resumen, cuenta=cuenta)
    print(json.dumps(resumen, ensure_ascii=False))
    return codigo


if __name__ == "__main__":
    sys.exit(main())
