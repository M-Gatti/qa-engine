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
    # Test Plans: plano 900, casos 5001..5003 com ponto Web; o 5003 também em outro plano (deve ser filtrado)
    ESTADO["pontos"] = [
        {"id": 7001, "testCase": {"id": "5001"}, "testPlan": {"id": "900"}, "configuration": {"name": "Web"}},
        {"id": 7002, "testCase": {"id": "5002"}, "testPlan": {"id": "900"}, "configuration": {"name": "Web"}},
        {"id": 7003, "testCase": {"id": "5003"}, "testPlan": {"id": "900"}, "configuration": {"name": "Web"}},
        {"id": 7999, "testCase": {"id": "5003"}, "testPlan": {"id": "111"}, "configuration": {"name": "Web"}},
    ]
    ESTADO["runs"] = {}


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
        caminho = urlparse(self.path).path
        m = re.match(r"^/[^/]+/[^/]+/_apis/test/Runs/(\d+)/results$", caminho)
        if m:
            return self._json(200, {"value": ESTADO["runs"][int(m.group(1))]["results"]})
        m = re.match(r"^/[^/]+/[^/]+/_apis/test/Runs/(\d+)/Results/(\d+)/attachments$", caminho)
        if m:
            r = next(x for x in ESTADO["runs"][int(m.group(1))]["results"] if x["id"] == int(m.group(2)))
            return self._json(200, {"value": r.get("anexos", [])})
        m = re.match(r"^/[^/]+/[^/]+/_apis/wit/workitems/(\d+)$", urlparse(self.path).path)
        if m and int(m.group(1)) in ESTADO["wi"]:
            return self._json(200, ESTADO["wi"][int(m.group(1))])
        self._json(404, {"message": "não encontrado"})

    def do_POST(self):
        ESTADO["metodos"].append(("POST", self.path))
        if not self._autorizado():
            return
        u = urlparse(self.path)
        if u.path.endswith("/_apis/test/points"):
            filtro = json.loads(self._corpo())["pointsFilter"]["testcaseIds"]
            return self._json(200, {"points": [p for p in ESTADO["pontos"] if int(p["testCase"]["id"]) in filtro]})
        if u.path.endswith("/_apis/test/runs"):
            corpo = json.loads(self._corpo())
            rid = 300 + len(ESTADO["runs"])
            ESTADO["runs"][rid] = {"name": corpo["name"], "plan": corpo["plan"]["id"], "state": "InProgress",
                                   "results": [{"id": 100000 + i, "testPoint": {"id": str(pid)}, "outcome": "None"}
                                               for i, pid in enumerate(corpo["pointIds"])]}
            return self._json(200, {"id": rid})
        m = re.match(r"^/[^/]+/[^/]+/_apis/test/Runs/(\d+)/Results/(\d+)/attachments$", u.path)
        if m:
            corpo = json.loads(self._corpo())
            r = next(x for x in ESTADO["runs"][int(m.group(1))]["results"] if x["id"] == int(m.group(2)))
            r.setdefault("anexos", []).append({"fileName": corpo["fileName"], "size": len(corpo["stream"])})
            return self._json(200, {"id": len(r["anexos"])})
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
        caminho = urlparse(self.path).path
        m = re.match(r"^/[^/]+/[^/]+/_apis/test/Runs/(\d+)/results$", caminho)
        if m:
            run = ESTADO["runs"][int(m.group(1))]
            for upd in json.loads(self._corpo()):
                r = next(x for x in run["results"] if x["id"] == upd["id"])
                r.update({"outcome": upd["outcome"], "state": upd.get("state"), "comment": upd.get("comment")})
            return self._json(200, {"value": run["results"]})
        m = re.match(r"^/[^/]+/[^/]+/_apis/test/Runs/(\d+)$", caminho)
        if m:
            ESTADO["runs"][int(m.group(1))].update(json.loads(self._corpo()))
            return self._json(200, {"id": int(m.group(1))})
        m = re.match(r"^/[^/]+/[^/]+/_apis/wit/workitems/(\d+)$", caminho)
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
