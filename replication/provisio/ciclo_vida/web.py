"""Orquestador del Caso D en vivo: captura → board de las webs (L4 + brazo R) → G3.

Escribe `board-web.json` dentro del snapshot recién capturado SOLO si la lista roja
(G3) da verde. Si da rojo, escribe `g3-rojo.json` con el número de patrón de cada
coincidencia (sin repetir el término) y sale con código 6.

Códigos: los de `captura_web` (0, 2, 3, 4, 5) y 6 = G3 en rojo o no verificable.

Uso:  python3 -m provisio.ciclo_vida.web --sitios sitios.json --clave sa.json \
          --salida snapshot-web/ --lista-roja /ruta/fuera/del/repo/lista-roja.txt
"""

import argparse
import json
import sys
from pathlib import Path

from .aggregator import is_stale
from ..gobernanza import citacion, lista_roja
from ..l1_ingesta import _google, captura_web
from ..l3_fusion import lectura_web
from ..l4_kpi import web as kpi_web

G3_ROJO = 6
FRESCURA_HORAS = 36  # G4: un snapshot más viejo se enseña como desactualizado


def board_completo(snapshot_dir):
    board = kpi_web.board_web(snapshot_dir)
    board["lecturas"] = lectura_web.lecturas(board)
    board["m1_brazo_R"] = citacion.tasa_citacion(board["lecturas"])
    return board


def publica_board(snapshot_dir, ruta_lista):
    """(código, resumen). Escribe board-web.json si G3 está en verde."""
    base = Path(snapshot_dir)
    try:
        patrones = lista_roja.carga(ruta_lista)
    except lista_roja.ListaRojaNoVerificable as e:
        return G3_ROJO, {"g3": str(e)}
    board = board_completo(base)
    texto = json.dumps(board, ensure_ascii=False)
    hallazgos = lista_roja.barre(texto, patrones)
    if hallazgos:
        resumen = {"g3": "rojo", "coincidencias": len(hallazgos),
                   "patrones": sorted({str(i) for i, _ in hallazgos})}
        (base / "g3-rojo.json").write_text(json.dumps(resumen), encoding="utf-8")
        return G3_ROJO, resumen
    (base / "board-web.json").write_text(
        json.dumps(board, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    return 0, {"g3": "verde", "m1_brazo_R": board["m1_brazo_R"]}


def board_para_pantalla(snapshot_dir, ruta_lista, ahora=None):
    """(estado_http, cuerpo) para la pantalla. Recalcula G3 en cada petición (lo que se
    proyecta es lo que se barre) y añade la frescura (G4). G3 en rojo o sin lista -> 503."""
    try:
        patrones = lista_roja.carga(ruta_lista)
    except lista_roja.ListaRojaNoVerificable as e:
        return 503, {"error": "g3", "detalle": str(e)}
    try:
        board = board_completo(snapshot_dir)
    except (OSError, ValueError, KeyError) as e:
        return 503, {"error": "snapshot", "detalle": str(e)}
    board["frescura"] = {
        "umbral_horas": FRESCURA_HORAS,
        "desactualizado": is_stale(board["capturedAt"], FRESCURA_HORAS * 3600 // 3, ahora),
    }
    hallazgos = lista_roja.barre(json.dumps(board, ensure_ascii=False), patrones)
    if hallazgos:
        return 503, {"error": "g3", "coincidencias": len(hallazgos)}
    return 200, board


def corre(cfg, cli, salida, ruta_lista, ahora=None):
    codigo, meta = captura_web.captura(cfg, cli, salida, ahora=ahora)
    if codigo not in (captura_web.OK, captura_web.PARCIAL):
        return codigo, meta
    c3, r3 = publica_board(Path(salida) / "actual", ruta_lista)
    meta = dict(meta, **r3)
    return (c3 or codigo), meta


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sitios", required=True)
    ap.add_argument("--clave", required=True)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--lista-roja", required=True)
    a = ap.parse_args(argv)
    try:
        cfg = captura_web.carga_config(a.sitios)
    except (OSError, ValueError, KeyError) as e:
        print("configuración no válida: %s" % e, file=sys.stderr)
        return captura_web.CONFIG_MAL
    try:
        cuenta, token = _google.token_cuenta_servicio(a.clave)
    except Exception as e:
        print("no se pudo acuñar el token: %s" % e, file=sys.stderr)
        return captura_web.G1_ROJO
    cli = captura_web.Cliente(_google.http_json, token, _google.http_texto)
    codigo, resumen = corre(cfg, cli, a.salida, a.lista_roja)
    print(json.dumps(dict(resumen, cuenta=cuenta), ensure_ascii=False))
    return codigo


if __name__ == "__main__":
    sys.exit(main())
