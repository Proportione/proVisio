"""Acceso a las API de Google para la captura en vivo (solo stdlib + `google-auth`).

`google-auth` se importa solo al acuñar el token (modo en vivo): los tests y el
modo snapshot no lo necesitan. El token se pide con un JWT firmado por la clave
de la cuenta de servicio y alcances de SOLO LECTURA.

El transporte HTTP es una función inyectable `(metodo, url, cuerpo, token) ->
(estado_http, json|None)`: los tests la sustituyen por fixtures y nunca tocan red.
"""

import json
import time
import urllib.error
import urllib.parse
import urllib.request

ALCANCES = (
    "https://www.googleapis.com/auth/analytics.readonly",
    "https://www.googleapis.com/auth/webmasters.readonly",
)
TIMEOUT_S = 30


def token_cuenta_servicio(ruta_clave, alcances=ALCANCES, http=None):
    """Acuña un token de acceso de la cuenta de servicio. Lanza si falla (fallo cerrado)."""
    from google.auth import crypt, jwt  # perezoso: solo en vivo

    with open(ruta_clave, encoding="utf-8") as f:
        info = json.load(f)
    firmante = crypt.RSASigner.from_service_account_info(info)
    ahora = int(time.time())
    asercion = jwt.encode(firmante, {
        "iss": info["client_email"], "scope": " ".join(alcances),
        "aud": info["token_uri"], "iat": ahora, "exp": ahora + 3600,
    })
    if isinstance(asercion, bytes):
        asercion = asercion.decode("ascii")
    cuerpo = urllib.parse.urlencode({
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
        "assertion": asercion,
    }).encode("ascii")
    req = urllib.request.Request(info["token_uri"], data=cuerpo,
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        token = json.load(r).get("access_token")
    if not token:
        raise RuntimeError("el servidor de tokens no devolvió access_token")
    return info["client_email"], token


def http_json(metodo, url, cuerpo=None, token=None):
    """Transporte real. Devuelve (estado_http, json o None). Un timeout o un error de
    red devuelven estado 0: quien llama lo trata como NO disponible, nunca como 0."""
    datos = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None
    cabeceras = {"Content-Type": "application/json"}
    if token:
        cabeceras["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=datos, headers=cabeceras, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            crudo = r.read()
            estado = r.status
    except urllib.error.HTTPError as e:
        crudo, estado = e.read(), e.code
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0, None
    try:
        return estado, json.loads(crudo) if crudo else None
    except ValueError:
        return estado, None


def http_texto(url, tope_bytes=4 * 1024 * 1024):
    """GET público que devuelve (estado_http, texto). Para fichas de tiendas de apps."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (provisio-replication)"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            return r.status, r.read(tope_bytes).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, None
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0, None
