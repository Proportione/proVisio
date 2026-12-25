"""G3 — Lista roja en la salida: nada de lo que no se puede enseñar llega a la pantalla.

Barre el texto que se va a enseñar (el JSON del board o el HTML) con:
  - los términos prohibidos de un fichero FUERA del repo público (puede contener
    nombres de clientes): una expresión regular por línea, sin distinguir mayúsculas;
    `#` empieza un comentario;
  - un patrón de correo electrónico, siempre.

Falla cerrado: si el fichero no existe o está vacío, no se puede verificar, y eso
cuenta como rojo (`ListaRojaNoVerificable`), nunca como «no hay nada prohibido».
"""

import re

CORREO = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class ListaRojaNoVerificable(Exception):
    pass


def carga(ruta):
    try:
        with open(ruta, encoding="utf-8") as f:
            lineas = [l.split("#", 1)[0].strip() for l in f]
    except OSError as e:
        raise ListaRojaNoVerificable("no se puede leer la lista roja: %s" % e)
    terminos = [l for l in lineas if l]
    if not terminos:
        raise ListaRojaNoVerificable("la lista roja está vacía")
    try:
        return [re.compile(t, re.IGNORECASE) for t in terminos]
    except re.error as e:
        raise ListaRojaNoVerificable("término no válido en la lista roja: %s" % e)


def barre(texto, patrones):
    """Lista de coincidencias [(n.º de patrón o 'correo', fragmento)]. Vacía = verde.
    Se devuelve el número de patrón, no el término, para no repetirlo en los registros."""
    hallazgos = []
    for i, p in enumerate(patrones, 1):
        for m in p.finditer(texto):
            hallazgos.append((i, m.group(0)))
    for m in CORREO.finditer(texto):
        hallazgos.append(("correo", m.group(0)))
    return hallazgos
