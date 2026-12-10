"""Servidor do site de demonstração: arquivos de demo/site + uma API fictícia para o qa explorar.
Uso manual: python demo/servidor_demo.py  (http://127.0.0.1:8765). Todos os dados são inventados."""
from __future__ import annotations

import json
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

SITE = Path(__file__).resolve().parent / "site"

COMUNICADOS = [
    {"id": 1, "titulo": "Calendário de provas publicado", "autor": {"nome": "Secretaria Demo", "email": "secretaria@demo.test"},
     "data": "2026-12-01"},
    {"id": 2, "titulo": "Biblioteca em horário especial", "autor": {"nome": "Biblioteca Demo", "email": "biblioteca@demo.test"},
     "data": "2026-12-05"},
]
ATIVIDADES = {
    "Aluno": [{"id": 10, "titulo": "Entrega do trabalho de Cálculo", "quando": "2026-12-12T10:00:00-03:00"}],
    "Docente": [{"id": 20, "titulo": "Lançar notas da turma A", "quando": "2026-12-11T18:00:00-03:00"},
                {"id": 21, "titulo": "Reunião de colegiado", "quando": "2026-12-15T14:00:00-03:00"}],
}


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, codigo: int, dados) -> None:
        corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _autorizado(self) -> bool:
        return self.headers.get("Authorization", "").startswith("Bearer tk-")

    def do_GET(self):  # noqa: N802
        u = urlparse(self.path)
        if u.path == "/vai-pra-fora.html":
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{self.server.server_address[1]}/login.html")
            self.end_headers()
            return
        if not u.path.startswith("/api/"):
            return super().do_GET()
        if not self._autorizado():
            return self._json(401, {"erro": "sem token"})
        if u.path == "/api/comunicados":
            return self._json(200, {"total": len(COMUNICADOS), "itens": COMUNICADOS})
        if u.path == "/api/atividades":
            perfil = (parse_qs(u.query).get("perfil") or ["Aluno"])[0]
            return self._json(200, ATIVIDADES.get(perfil, []))
        if u.path.startswith("/api/comunicados/"):
            cid = u.path.rsplit("/", 1)[-1]
            achado = [c for c in COMUNICADOS if str(c["id"]) == cid]
            return self._json(200, achado[0]) if achado else self._json(404, {"erro": "não encontrado"})
        return self._json(404, {"erro": "rota inexistente"})

    def do_POST(self):  # noqa: N802
        u = urlparse(self.path)
        tamanho = int(self.headers.get("Content-Length") or 0)
        corpo = self.rfile.read(tamanho) if tamanho else b""
        if u.path == "/rum":  # "telemetria de terceiro" (a página chama por outro host: localhost)
            self.send_response(202)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if not self._autorizado():
            return self._json(401, {"erro": "sem token"})
        if u.path == "/api/visto":
            try:
                dados = json.loads(corpo or b"{}")
            except ValueError:
                return self._json(400, {"erro": "json inválido"})
            return self._json(201, {"ok": True, "comunicado": dados.get("comunicado")})
        return self._json(404, {"erro": "rota inexistente"})


def iniciar(porta: int = 8765) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", porta), partial(Handler, directory=str(SITE)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


if __name__ == "__main__":
    s = iniciar()
    print("demo em http://127.0.0.1:8765 (Ctrl+C para sair)")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        s.shutdown()
