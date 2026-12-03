"""Azure DevOps falso para a demo e os testes: work items, anexos e PATCH de relações.
Uso: python demo/fake_ado.py [porta]   (padrão 8766). Work items: 101 (Task) e 102 (Bug)."""
from __future__ import annotations

import json
import re
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ESTADO: dict = {}


def resetar() -> None:
    ESTADO.clear()
    ESTADO["anexos"] = {}  # id -> (nome, bytes)
    ESTADO["wi"] = {
        101: {"id": 101, "rev": 1, "fields": {"System.WorkItemType": "Task", "System.Title": "[QA] DEMO-1"}, "relations": []},
        102: {"id": 102, "rev": 1, "fields": {"System.WorkItemType": "Bug", "System.Title": "Bug da demo"}, "relations": []},
        103: {"id": 103, "rev": 1, "fields": {"System.WorkItemType": "Task", "System.Title": "Task sem prefixo"}, "relations": []},
    }
    ESTADO["historico"] = []
    ESTADO["metodos"] = []


resetar()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # silencioso
        pass

    def _json(self, codigo: int, corpo: dict) -> None:
        dados = json.dumps(corpo).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def _corpo(self) -> bytes:
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def _autorizado(self) -> bool:
        if not (self.headers.get("Authorization") or "").startswith("Basic "):
            self._json(401, {"message": "sem token"})
            return False
        return True

    def do_GET(self):
        ESTADO["metodos"].append(("GET", self.path))
        if not self._autorizado():
            return
        m = re.match(r"^/[^/]+/[^/]+/_apis/wit/workitems/(\d+)$", urlparse(self.path).path)
        if m and int(m.group(1)) in ESTADO["wi"]:
            return self._json(200, ESTADO["wi"][int(m.group(1))])
        self._json(404, {"message": "não encontrado"})

    def do_POST(self):
        ESTADO["metodos"].append(("POST", self.path))
        if not self._autorizado():
            return
        u = urlparse(self.path)
        if u.path.endswith("/_apis/wit/attachments"):
            nome = parse_qs(u.query).get("fileName", ["sem-nome"])[0]
            aid = str(uuid.uuid4())
            ESTADO["anexos"][aid] = (nome, self._corpo())
            host = f"http://{self.headers.get('Host')}"
            return self._json(201, {"id": aid, "url": f"{host}/_apis/wit/attachments/{aid}"})
        self._json(404, {"message": "rota"})

    def do_PATCH(self):
        ESTADO["metodos"].append(("PATCH", self.path))
        if not self._autorizado():
            return
        m = re.match(r"^/[^/]+/[^/]+/_apis/wit/workitems/(\d+)$", urlparse(self.path).path)
        if not m or int(m.group(1)) not in ESTADO["wi"]:
            return self._json(404, {"message": "não encontrado"})
        if self.headers.get("Content-Type") != "application/json-patch+json":
            return self._json(415, {"message": "content-type"})
        wi = ESTADO["wi"][int(m.group(1))]
        ops = json.loads(self._corpo())
        for op in ops:
            if op["op"] == "test" and op["path"] == "/rev" and op["value"] != wi["rev"]:
                return self._json(412, {"message": "rev mudou"})
        for op in ops:
            if op["path"] == "/relations/-":
                aid = op["value"]["url"].rsplit("/", 1)[-1]
                nome = ESTADO["anexos"][aid][0]
                attrs = {**op["value"].get("attributes", {}), "name": nome,
                         "resourceSize": len(ESTADO["anexos"][aid][1])}
                wi["relations"].append({"rel": op["value"]["rel"], "url": op["value"]["url"], "attributes": attrs})
            elif op["path"] == "/fields/System.History":
                ESTADO["historico"].append(op["value"])
        wi["rev"] += 1
        self._json(200, wi)

    def do_DELETE(self):
        ESTADO["metodos"].append(("DELETE", self.path))
        self._json(405, {"message": "não"})


def iniciar(porta: int = 8766) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", porta), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


if __name__ == "__main__":
    porta = int(sys.argv[1]) if len(sys.argv) > 1 else 8766
    print(f"Azure DevOps falso em http://127.0.0.1:{porta} (Ctrl+C para sair)")
    ThreadingHTTPServer(("127.0.0.1", porta), Handler).serve_forever()
