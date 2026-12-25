"""Brazo R de las tres webs: una frase por KPI, con la cifra y la señal que la respalda.

Determinista (sin LLM): cada cifra de la frase sale del board y cada afirmación lleva
`citas` que `gobernanza.citacion` puede auditar (M1). Un estado sin dato se redacta
como tal, nunca como «0».
"""

from ..l2_normalizacion import tri_estado

PAISES = {"esp": "España", "prt": "Portugal", "per": "Perú", "mex": "México",
          "usa": "EE. UU.", "gbr": "Reino Unido", "fra": "Francia", "deu": "Alemania",
          "ita": "Italia", "arg": "Argentina", "col": "Colombia", "chl": "Chile",
          "bra": "Brasil", "ind": "India", "chn": "China", "sgp": "Singapur",
          "can": "Canadá", "nld": "Países Bajos", "irl": "Irlanda", "che": "Suiza"}
MIN_IMPRESIONES_PAIS = 100  # por debajo, un CTR alto es ruido


def _n(x):
    """Entero con punto de millar (es-ES)."""
    return "{:,}".format(int(x)).replace(",", ".")


def _pct(x, decimales=1):
    return ("{:.%df}" % decimales).format(100 * x).replace(".", ",") + " %"


def _pais(codigo):
    return PAISES.get(codigo, codigo.upper())


def lectura_visibilidad(sid, k):
    cita = ["s1.%s.totales" % sid]
    if k["estado"] != tri_estado.VALOR:
        return {"kpi": "visibilidad", "texto": "Search Console no disponible.", "citas": cita}
    t = "%s impresiones y %s clics" % (_n(k["impresiones"]), _n(k["clics"]))
    if k.get("variacion_impresiones") is not None:
        signo = "+" if k["variacion_impresiones"] >= 0 else "−"
        t += "; impresiones %s%s frente a los 28 días anteriores (%s)" % (
            signo, _pct(abs(k["variacion_impresiones"]), 0), _n(k["impresiones_previa"]))
    if k.get("peso_marca") is not None:
        t += "; la marca pesa el %s" % _pct(k["peso_marca"])
        cita.append("s1.%s.marca" % sid)
    return {"kpi": "visibilidad", "texto": t + ".", "citas": cita}


def lectura_contacto(sid, k):
    cita = ["s2.%s" % sid]
    e = k["estado"]
    if e == tri_estado.NA_ESTRUCTURAL:
        return {"kpi": "contacto", "texto": "N/A estructural: %s." % k.get("razon"), "citas": cita}
    if e == tri_estado.NO_MEDIDO:
        return {"kpi": "contacto", "citas": cita, "texto":
                "Sin serie desde el %s: cambio de medición, no de negocio." % k.get("desde")}
    if e == tri_estado.NO_DISPONIBLE:
        return {"kpi": "contacto", "texto": "GA4 no disponible.", "citas": cita}
    detalle = ", ".join("%s %d" % (ev, n) for ev, n in sorted(k["por_evento"].items()) if n)
    t = "%d %s de contacto en %s sesiones" % (
        k["total"], "señal" if k["total"] == 1 else "señales", _n(k["sesiones"]))
    if detalle:
        t += ": " + detalle
    t += " (%s)" % k["etiqueta"]
    if e == tri_estado.TRAZA:
        t += ". Traza: %s" % (k.get("nota") or "por debajo del umbral")
    return {"kpi": "contacto", "texto": t + ".", "citas": cita}



def lectura_servicios(sid, k):
    cita = ["s1.%s.servicios" % sid]
    grupos = [g for g in (k.get("grupos") or []) if g["servicio"] != "otras páginas"]
    if k["estado"] != tri_estado.VALOR or not grupos:
        return {"kpi": "servicios", "texto": "Sin grupos de servicio configurados.", "citas": cita}
    g = max(grupos, key=lambda g: (g["clicks"], g["impressions"]))
    return {"kpi": "servicios", "citas": cita, "texto": "%s concentra %s clics y %s impresiones." % (
        g["servicio"], _n(g["clicks"]), _n(g["impressions"]))}


def lectura_paises(sid, k):
    """Compara el país con más impresiones con el de mejor CTR (con volumen suficiente)."""
    cita = ["s1.%s.paises" % sid]
    filas = [f for f in (k.get("filas") or []) if f["pais"] != "otros"]
    if k["estado"] != tri_estado.VALOR or not filas:
        return {"kpi": "paises", "texto": "Sin datos por país.", "citas": cita}
    mayor = max(filas, key=lambda f: (f["impressions"], f["pais"]))
    candidatos = [f for f in filas if f["impressions"] >= MIN_IMPRESIONES_PAIS and f["ctr"] is not None]
    mejor = max(candidatos, key=lambda f: (f["ctr"], f["impressions"])) if candidatos else None
    def frag(f):
        return "%s: CTR del %s con %s impresiones" % (_pais(f["pais"]), _pct(f["ctr"]), _n(f["impressions"]))
    if mejor is None or mejor["pais"] == mayor["pais"]:
        return {"kpi": "paises", "texto": frag(mayor) + ".", "citas": cita}
    return {"kpi": "paises", "texto": frag(mejor) + "; " + frag(mayor) + ".", "citas": cita}


def lecturas(board):
    """Afirmaciones del brazo R para todo el board, en orden de sitio y de KPI."""
    out = []
    for s in board["sitios"]:
        k = s["kpis"]
        for a in (lectura_visibilidad(s["id"], k["visibilidad"]),
                  lectura_contacto(s["id"], k["contacto"]),
                  lectura_servicios(s["id"], k["servicios"]),
                  lectura_paises(s["id"], k["paises"])):
            a["sitio"] = s["id"]
            out.append(a)
    return out
