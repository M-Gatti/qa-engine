"""Defeito plantado na loja de treino: um proxy na frente dela que estraga a resposta de uma API.

A loja continua a original; ligar e desligar o defeito não mexe nela:

    srv = iniciar("http://127.0.0.1:3000", 3001)
    srv.defeitos.add("quantidade-da-cesta")
"""
from __future__ import annotations

import http.client
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


def _quantidade_da_cesta(corpo: dict) -> None:
    for produto in corpo["data"]["Products"]:
        produto["BasketItem"]["quantity"] += 1


# nome: (método, caminho, o que muda no JSON da resposta)
DEFEITOS = {"quantidade-da-cesta": ("GET", r"/rest/basket/\d+", _quantidade_da_cesta)}

# do trecho entre navegador e proxy, ou que trariam resposta compactada ou "não mudou" (sem corpo para alterar)
FORA = {"connection", "keep-alive", "upgrade", "transfer-encoding", "content-length", "accept-encoding", "if-none-match"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # silencioso
        pass

    def _passar(self) -> None:
        corpo = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        loja = http.client.HTTPConnection(self.server.destino, timeout=60)
        try:
            loja.request(self.command, self.path, corpo or None,
                         {k: v for k, v in self.headers.items() if k.lower() not in FORA})
            resp = loja.getresponse()
            dados = resp.read()
        except OSError:
            return self.send_error(502)
        finally:
            loja.close()
        for nome in self.server.defeitos:
            metodo, caminho, mudar = DEFEITOS[nome]
            if resp.status == 200 and metodo == self.command and re.fullmatch(caminho, urlsplit(self.path).path):
                conteudo = json.loads(dados)
                mudar(conteudo)
                dados = json.dumps(conteudo).encode()
        try:
            self.send_response(resp.status)
            for k, v in resp.getheaders():
                if k.lower() not in FORA:
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)
        except ConnectionError:
            pass  # o navegador fechou antes da resposta

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _passar


def iniciar(destino: str, porta: int) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", porta), Handler)
    srv.destino, srv.defeitos = urlsplit(destino).netloc, set()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
