"""Servidor HTTP del artefacto (solo stdlib). Deriva de wallboard/server.py.

Rutas:
  GET /api/board  -> JSON del último board (de cache o pasada única sobre snapshot)
  GET /web        -> pantalla de las tres webs (Caso D en vivo), si se arranca con
                     --snapshot-web
  GET /api/web    -> board de las webs con G3 (lista roja) y G4 (frescura) aplicados
  GET /           -> web/index.html
  GET /<estatico> -> ficheros de web/ (css, js)

Bind 0.0.0.0:8080 (LAN/Tailscale, NO WAN). Arranca el aggregator en un hilo de fondo
que refresca la cache desde el snapshot congelado (modo evaluación, determinista).

Uso:  python -m provisio.l5_presentacion.server  ->  http://localhost:8080/
      python -m provisio.l5_presentacion.server --snapshot-web snapshot-web/actual \
          --lista-roja /ruta/fuera/del/repo/lista-roja.txt  ->  http://localhost:8080/web
      (con --snapshot-web escucha solo en 127.0.0.1: sin red, sin credenciales)
"""

import argparse
import json
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..ciclo_vida.aggregator import Aggregator, build_board
from ..ciclo_vida.cache import Cache
from ..ciclo_vida import web as web_orq

WEB_DIR = Path(__file__).resolve().parent / "web"


def _safe_static(rel):
    """Resuelve `rel` dentro de web/ sin path traversal. None si no existe."""
    rel = rel.lstrip("/")
    candidate = (WEB_DIR / rel).resolve()
    try:
        candidate.relative_to(WEB_DIR)
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


class Handler(BaseHTTPRequestHandler):
    cache = None  # inyectado por make_server
    snapshot_web = None  # directorio del snapshot de las webs (modo --snapshot-web)
    lista_roja = None

    def _send(self, code, body, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/board":
            board = (self.cache and self.cache.get_board()) or build_board()
            self._send(200, json.dumps(board, ensure_ascii=False).encode("utf-8"))
            return
        if path == "/api/web":
            if not self.snapshot_web:
                self._send(404, b'{"error":"sin --snapshot-web"}')
                return
            estado, cuerpo = web_orq.board_para_pantalla(self.snapshot_web, self.lista_roja)
            self._send(estado, json.dumps(cuerpo, ensure_ascii=False).encode("utf-8"))
            return
        if path == "/web":
            path = "/web.html"
        if path == "/":
            path = "/index.html"
        static = _safe_static(path)
        if static is None:
            self._send(404, b'{"error":"not_found"}')
            return
        ctype = mimetypes.guess_type(str(static))[0] or "application/octet-stream"
        self._send(200, static.read_bytes(), ctype)

    def log_message(self, *args):
        pass


def make_server(config=None, cache=None, port=8080, snapshot_web=None, lista_roja=None,
                bind="0.0.0.0"):
    cache = cache or Cache()
    Handler.cache = cache
    Handler.snapshot_web = snapshot_web
    Handler.lista_roja = lista_roja
    httpd = ThreadingHTTPServer((bind, int(port)), Handler)
    return httpd, cache


def main(argv=None):
    ap = argparse.ArgumentParser(description="ProVisio L5")
    ap.add_argument("--snapshot-web", help="snapshot de las webs (p. ej., snapshot-web/actual)")
    ap.add_argument("--lista-roja", help="lista de términos de G3, fuera del repo")
    ap.add_argument("--port", type=int, default=8080)
    a = ap.parse_args(argv)
    if a.snapshot_web:
        if not a.lista_roja:
            ap.error("--snapshot-web exige --lista-roja (G3 falla cerrado)")
        httpd, _ = make_server(port=a.port, snapshot_web=a.snapshot_web,
                               lista_roja=a.lista_roja, bind="127.0.0.1")
        print("ProVisio · tres webs en http://localhost:%d/web  (Ctrl-C para salir)" % a.port)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            httpd.shutdown()
        return
    httpd, cache = make_server(port=a.port)
    agg = Aggregator({"mode": "snapshot"}, cache)
    threading.Thread(target=agg.run, daemon=True).start()
    print("ProVisio L5 en http://localhost:8080/  (Ctrl-C para salir)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        agg.stop()
        httpd.shutdown()


if __name__ == "__main__":
    main()
