"""L4 — Cuatro KPI por web a partir del snapshot de la captura en vivo (Caso D).

  visibilidad  (K4) impresiones y clics de Search Console, su variación frente a la
                    ventana previa y el peso de la marca.
  contacto     (K1) eventos de contacto de GA4. Etiqueta fija: «señal web, no lead
                    del CRM». Hereda el estado de S2 (N/A, traza, no medido…).
  servicios         clics e impresiones de Search Console por grupo de páginas.
  paises            clics, impresiones y CTR de Search Console por país. Se toma de
                    Search Console porque existe en todas las webs y no depende de cookies.

Ningún KPI convierte un estado sin dato en 0. Si un bloque está `no_disponible` y hay
último dato bueno, se usa ese, marcado `desactualizado` con su fecha.
"""

import json
from datetime import date
from pathlib import Path

from ..l2_normalizacion import tri_estado

ETIQUETA_CONTACTO = "señal web, no lead del CRM"
UMBRAL_CAIDA = 0.5  # una bajada de la mitad o más frente a la ventana previa


def _lee(ruta):
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        return None


def resuelve(bloque):
    """(bloque utilizable, desactualizado, estado original). Con `no_disponible` y
    último bueno, devuelve el último bueno marcado; sin él, el propio bloque vacío."""
    if bloque is None:
        return None, False, tri_estado.NO_DISPONIBLE
    if bloque.get("estado") == tri_estado.NO_DISPONIBLE:
        previo = bloque.get("ultimo_bueno")
        if previo:
            return previo, True, tri_estado.NO_DISPONIBLE
        return None, False, tri_estado.NO_DISPONIBLE
    return bloque, False, bloque.get("estado")


def _variacion(actual, previa):
    if not previa:
        return None
    return round((actual - previa) / previa, 3)


def kpi_visibilidad(s1):
    if s1 is None:
        return tri_estado.no_disponible("Search Console no respondió y no hay dato previo")
    t, p = s1["totales"], s1.get("totales_previa") or {}
    marca = s1.get("marca") or {}
    return {
        "estado": tri_estado.VALOR, "familia": "K4",
        "impresiones": t["impressions"], "clics": t["clicks"], "ctr": t.get("ctr"),
        "posicion": t.get("position"),
        "impresiones_previa": p.get("impressions"),
        "variacion_impresiones": _variacion(t["impressions"], p.get("impressions")),
        "peso_marca": (round(marca["impressions"] / t["impressions"], 3)
                       if t["impressions"] and marca.get("impressions") is not None else None),
    }


def kpi_contacto(s2):
    if s2 is None:
        return dict(tri_estado.no_disponible("GA4 no respondió y no hay dato previo"),
                    familia="K1", etiqueta=ETIQUETA_CONTACTO)
    estado = s2.get("estado")
    if estado in (tri_estado.NA_ESTRUCTURAL, tri_estado.NO_MEDIDO):
        return dict(s2, familia="K1", etiqueta=ETIQUETA_CONTACTO)
    eventos = s2.get("contacto") or {}
    return {
        "estado": estado, "familia": "K1", "etiqueta": ETIQUETA_CONTACTO,
        "total": sum(eventos.values()), "por_evento": eventos,
        "sesiones": s2.get("sesiones"), "sesiones_previa": s2.get("sesiones_previa"),
        "dias_medidos": s2.get("dias_medidos"), "nota": s2.get("nota"),
    }


def kpi_servicios(s1):
    if s1 is None:
        return tri_estado.no_disponible("Search Console no respondió y no hay dato previo")
    return {"estado": tri_estado.VALOR, "grupos": s1.get("servicios", [])}


def kpi_paises(s1):
    if s1 is None:
        return tri_estado.no_disponible("Search Console no respondió y no hay dato previo")
    filas = [dict(p, ctr=(round(p["clicks"] / p["impressions"], 4) if p["impressions"] else None))
             for p in s1.get("paises", [])]
    return {"estado": tri_estado.VALOR, "filas": filas}


def alertas_sitio(sid, s1, s2):
    """Caídas de la mitad o más. Un estado sin dato nunca dispara una caída (G5)."""
    out = []
    if s1 is not None:
        v = _variacion(s1["totales"]["impressions"], (s1.get("totales_previa") or {}).get("impressions"))
        if v is not None and v <= -UMBRAL_CAIDA:
            out.append({"sitio": sid, "senal": "S1", "tipo": "caida",
                        "variacion": v, "citas": ["s1.%s.totales" % sid]})
    if s2 is not None and s2.get("estado") in (tri_estado.VALOR, tri_estado.TRAZA):
        dias = s2.get("dias_medidos") or 1
        previa = s2.get("sesiones_previa") or 0
        ventana_previa = s2.get("ventana_previa") or {}
        dias_previa = 28
        if ventana_previa:
            dias_previa = (date.fromisoformat(ventana_previa["fin"])
                           - date.fromisoformat(ventana_previa["inicio"])).days + 1
        if previa:
            v = round((s2["sesiones"] / dias - previa / dias_previa) / (previa / dias_previa), 3)
            if v <= -UMBRAL_CAIDA:
                out.append({"sitio": sid, "senal": "S2", "tipo": "caida",
                            "variacion": v, "citas": ["s2.%s.sesiones" % sid]})
    return out


def board_web(snapshot_dir):
    """Board de las webs desde `<snapshot_dir>` (un sello o el enlace `actual`)."""
    base = Path(snapshot_dir)
    meta = _lee(base / "captura.json")
    if meta is None:
        raise FileNotFoundError("no hay captura.json en %s" % base)
    sitios, alertas = [], []
    for s in meta["sitios"]:
        sid = s["id"]
        s1_raw = _lee(base / sid / "s1-search-console.json")
        s2_raw = _lee(base / sid / "s2-ga4.json")
        s1, s1_viejo, s1_estado = resuelve(s1_raw)
        s2, s2_viejo, s2_estado = resuelve(s2_raw)
        tiendas = _lee(base / sid / "tiendas.json")
        sitios.append({
            "id": sid, "dominio": s.get("dominio", sid),
            "s1": {"estado": s1_estado, "desactualizado": s1_viejo,
                   "capturedAt": (s1 or {}).get("capturedAt")},
            "s2": {"estado": s2_estado if s2_estado == tri_estado.NO_DISPONIBLE
                   else (s2 or {}).get("estado", s2_estado),
                   "desactualizado": s2_viejo, "capturedAt": (s2 or {}).get("capturedAt"),
                   "razon": (s2 or s2_raw or {}).get("razon"),
                   "nota": (s2 or {}).get("nota"), "desde": (s2 or {}).get("desde")},
            "kpis": {
                "visibilidad": kpi_visibilidad(s1),
                "contacto": kpi_contacto(s2),
                "servicios": kpi_servicios(s1),
                "paises": kpi_paises(s1),
            },
            "tiendas": tiendas,
        })
        alertas.extend(alertas_sitio(sid, s1, s2))
    return {"esquema": "web-v1", "capturedAt": meta["capturedAt"],
            "ventana": meta["ventana"], "ventana_previa": meta.get("ventana_previa"),
            "sitios": sitios, "alertas": alertas}
