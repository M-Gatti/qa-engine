"""Azure DevOps falso para a demo e os testes: work items, anexos e PATCH de relações.
Uso: python demo/fake_ado.py [porta]   (padrão 8766). Work items: 101 (Task) e 102 (Bug)."""
from __future__ import annotations

import json
import re
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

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
    # qa casos / qa importar: PBI 200 (ligada ao caso 5001) e suítes do plano 900, com 2 casos por página
    campos = {"System.AreaPath": "Demo", "System.IterationPath": "Demo\\Sprint 1"}
    ESTADO["wi"][200] = {"id": 200, "rev": 1, "fields": {"System.WorkItemType": "Product Backlog Item", **campos},
                         "relations": [{"rel": "Microsoft.VSTS.Common.TestedBy-Forward", "url": "http://x/_apis/wit/workItems/5001"}]}
    ESTADO["wi"][5001] = {"id": 5001, "rev": 1, "relations": [], "fields": {
        "System.WorkItemType": "Test Case", "System.Title": "Validar lista", "System.Description": "<div>PBI #200 · Cobre: CA001, RGN002</div>",
        "Microsoft.VSTS.TCM.Steps": '<steps id="0" last="3"><step id="2" type="ActionStep"><parameterizedString isformatted="true">'
        '&lt;DIV&gt;&lt;P&gt;Quando abrir a &lt;b&gt;lista&lt;/b&gt;&lt;/P&gt;&lt;/DIV&gt;</parameterizedString><parameterizedString isformatted="true">'
        '&lt;P&gt;A lista &amp;amp; o total aparecem&lt;/P&gt;</parameterizedString><description/></step></steps>'}}
    ESTADO["suites"] = {10: [5001, 5002, 5003], 11: []}
    ESTADO["falhar_suite"] = False
    # qa baixar / qa bug / qa fechar: PBI 201 com a Task 104 e o Bug 102 ligados
    ESTADO["estados"] = {"Task": ["A fazer", "Feita"], "Product Backlog Item": ["Em teste", "Liberada"], "Bug": ["Aberto"]}
    ESTADO["recusar_criacao"] = False
    pessoa = {"displayName": "Pessoa QA", "uniqueName": "qa@exemplo.com"}
    ESTADO["wi"][104] = {"id": 104, "rev": 1, "fields": {"System.WorkItemType": "Task", "System.Title": "[QA] Testar 201",
                         "System.State": "A fazer", "System.AssignedTo": pessoa},
                         "relations": [{"rel": "AttachedFile", "url": "http://x/a", "attributes": {"name": "201_web.webm"}}]}
    ESTADO["wi"][201] = {"id": 201, "rev": 1, "fields": {
        "System.WorkItemType": "Product Backlog Item", "System.Title": "Menu do aluno", "System.State": "Em teste",
        "System.AssignedTo": pessoa, "System.ChangedDate": "2026-12-20T10:00:00Z", **campos,
        "System.Description": "<div>Como <b>aluno</b>,&nbsp;quero o menu<br>para navegar</div><img src='x'>",
        "Microsoft.VSTS.Common.AcceptanceCriteria": "<ul><li>CA001 &amp; ordem</li><li><p>CA002 ícone</p></li></ul>"},
        "relations": [{"rel": "System.LinkTypes.Hierarchy-Forward", "url": f"http://x/_apis/wit/workItems/{i}"} for i in (104, 102, 999)]}


resetar()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # silencioso
        pass

    def _json(self, codigo: int, corpo: dict, cabecalhos: dict | None = None) -> None:
        dados = json.dumps(corpo).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(dados)))
        for k, v in (cabecalhos or {}).items():
            self.send_header(k, v)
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
        m = re.match(r"^/[^/]+/[^/]+/_apis/testplan/Plans/900/Suites/(\d+)/TestCase$", caminho)
        if m:
            q = parse_qs(urlparse(self.path).query)
            ids, i = ESTADO["suites"][int(m.group(1))], int(q.get("continuationToken", ["0"])[0])
            nomes = {k: w["fields"].get("System.Title", "") for k, w in ESTADO["wi"].items()}
            return self._json(200, {"value": [{"workItem": {"id": x, "name": nomes.get(x, f"caso {x}")}} for x in ids[i:i + 2]]},
                              {"x-ms-continuationtoken": str(i + 2)} if i + 2 < len(ids) else {})
        if caminho.endswith("/_apis/wit/workitems"):
            ids = parse_qs(urlparse(self.path).query)["ids"][0].split(",")
            omitir = "errorPolicy=omit" in self.path  # o Azure devolve null no lugar do que a conta não enxerga
            return self._json(200, {"value": [ESTADO["wi"].get(int(x)) for x in ids if omitir or int(x) in ESTADO["wi"]]})
        m = re.match(r"^/[^/]+/[^/]+/_apis/wit/workitemtypes/([^/]+)/states$", caminho)
        if m:
            return self._json(200, {"value": [{"name": e} for e in ESTADO["estados"][unquote(m.group(1))]]})
        m = re.match(r"^/[^/]+/[^/]+/_apis/wit/workitems/(\d+)$", urlparse(self.path).path)
        if m and int(m.group(1)) in ESTADO["wi"]:
            return self._json(200, ESTADO["wi"][int(m.group(1))])
        self._json(404, {"message": "não encontrado"})

    def do_POST(self):
        ESTADO["metodos"].append(("POST", self.path))
        if not self._autorizado():
            return
        u = urlparse(self.path)
        m = re.match(r"^/[^/]+/[^/]+/_apis/testplan/Plans/900/Suites/(\d+)/TestCase$", u.path)
        if m:
            corpo = json.loads(self._corpo())
            if ESTADO["falhar_suite"]:
                return self._json(500, {"message": "caiu"})
            ESTADO["suites"][int(m.group(1))] += [i["workItem"]["id"] for i in corpo]
            ESTADO["ultima_suite"] = corpo
            for i in corpo:  # caso que entra na suíte ganha um ponto de teste, como no Azure
                caso = i["workItem"]["id"]
                ESTADO["pontos"].append({"id": 8000 + caso, "testCase": {"id": str(caso)}, "testPlan": {"id": "900"},
                                         "configuration": {"name": "Web"}})
            return self._json(200, {"value": []})
        m = re.match(r"^/[^/]+/[^/]+/_apis/wit/workitems/\$([^/]+)$", u.path)
        if m:
            if self.headers.get("Content-Type") != "application/json-patch+json":
                return self._json(415, {"message": "content-type"})
            ops = json.loads(self._corpo())
            if ESTADO["recusar_criacao"]:
                return self._json(400, {"message": "campo vazio"})
            if parse_qs(u.query).get("validateOnly") == ["true"]:
                return self._json(200, {"id": 0})
            novo = 6000 + sum(k >= 6000 for k in ESTADO["wi"])
            ESTADO["wi"][novo] = {"id": novo, "rev": 1, "relations": [o["value"] for o in ops if o["path"] == "/relations/-"],
                                  "fields": {"System.WorkItemType": unquote(m.group(1)), **{o["path"][8:]: o["value"] for o in ops if o["path"].startswith("/fields/")}}}
            return self._json(200, {"id": novo})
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
            elif op["path"] == "/fields/System.AssignedTo":
                wi["fields"].pop("System.AssignedTo", None)  # valor vazio tira o responsável
                if op["value"]:
                    wi["fields"]["System.AssignedTo"] = {"displayName": op["value"], "uniqueName": op["value"]}
            elif op["path"].startswith("/fields/"):
                wi["fields"][op["path"][8:]] = op["value"]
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
