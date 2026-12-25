"""Codec de 3 estados (invariante del blueprint).

Distingue tres cosas que un `0` colapsaría y que romperían el claim de frontera:

  NA_ESTRUCTURAL  — ausencia por restricción dura del tenant (S3: googleAdsCustomerId
                    = null). NO entra en normalizaciones ni razones (no divide el
                    vector de señales). La ausencia ES el dato.
  TRAZA           — magnitud medida cerca de cero pero presente (S4: 4 sesiones social).
                    Cuenta como señal, marcada como no-accionable.
  VALOR           — magnitud medida ordinaria.

Dos estados más para la captura en vivo (Caso D sobre tres webs). Tampoco son 0:

  NO_DISPONIBLE   — la medición falló (403, timeout, respuesta vacía o malformada).
                    Es un FALLO, no un «no hay nada»: la captura sale con código ≠ 0
                    y la pantalla enseña el último dato bueno marcado como desactualizado.
  NO_MEDIDO       — se dejó de medir por decisión (p. ej., la web dejó de cargar la
                    etiqueta de analítica en una fecha). Desde esa fecha no hay serie:
                    una caída a cero sería un cambio de instrumentación, no de negocio.
"""

NA_ESTRUCTURAL = "na_estructural"
TRAZA = "traza"
VALOR = "valor"
NO_DISPONIBLE = "no_disponible"
NO_MEDIDO = "no_medido"


def na_estructural(razon):
    """Celda estructuralmente vacía. `valor=None` a propósito: no es 0."""
    return {"estado": NA_ESTRUCTURAL, "razon": razon, "valor": None}


def traza(valor, umbral):
    """Magnitud presente pero por debajo de `umbral` -> traza (no-accionable)."""
    estado = TRAZA if (valor is not None and valor <= umbral) else VALOR
    return {"estado": estado, "valor": valor, "umbral": umbral}


def no_disponible(razon):
    """La medición falló. `valor=None`: un error nunca es un 0."""
    return {"estado": NO_DISPONIBLE, "razon": razon, "valor": None}


def no_medido(razon, desde):
    """Se dejó de medir por decisión desde `desde` (AAAA-MM-DD). `valor=None`."""
    return {"estado": NO_MEDIDO, "razon": razon, "desde": desde, "valor": None}


def es_na(x):
    return isinstance(x, dict) and x.get("estado") == NA_ESTRUCTURAL


def es_computable(x):
    """True si el estado puede entrar en normalizaciones/razones: ni N/A estructural,
    ni no disponible, ni no medido."""
    return not (isinstance(x, dict) and x.get("estado") in (NA_ESTRUCTURAL, NO_DISPONIBLE, NO_MEDIDO))
