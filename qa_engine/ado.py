"""Cliente mínimo do Azure DevOps com travas: só GET/POST/PATCH, só o host, a organização,
o projeto e os work items liberados; token só por variável de ambiente e fora de repr e log."""
from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request

API = "7.1"
METODOS_PERMITIDOS = {"GET", "POST", "PATCH"}
URL_PADRAO = "https://dev.azure.com"  # o serviço da Microsoft; ado.url_base troca (servidor próprio)
FILHO_DE = "System.LinkTypes.Hierarchy-Reverse"
RELACIONADO = "System.LinkTypes.Related"


class ErroTrava(Exception):
    pass


class ErroApi(Exception):
    pass


class AdoCliente:
    def __init__(self, url_base: str, organizacao: str, projeto: str, token: str, work_items_liberados: set[int]):
        if not token:
            raise ErroTrava("token vazio: defina a variável do PAT no .env")
        if not organizacao or not projeto:
            raise ErroTrava("ado.organizacao e ado.projeto são obrigatórios no qa.config.yaml")
        self.url_base = url_base.rstrip("/")
        self.organizacao = organizacao
        self.projeto = projeto
        self.liberados = set(work_items_liberados)
        self._auth = "Basic " + base64.b64encode(f":{token}".encode()).decode()
        self._host = urllib.parse.urlparse(self.url_base).netloc

    def __repr__(self) -> str:  # nunca mostra o token
        return f"AdoCliente({self.url_base}/{self.organizacao}/{self.projeto}, liberados={sorted(self.liberados)})"

    # ----- base -----
    def _url(self, caminho: str, **params) -> str:
        params = {"api-version": API, **params}
        org = urllib.parse.quote(self.organizacao)
        proj = urllib.parse.quote(self.projeto)
        return f"{self.url_base}/{org}/{proj}/_apis/{caminho}?{urllib.parse.urlencode(params)}"

    def _req(self, metodo: str, url: str, corpo: bytes | None = None, tipo: str = "application/json"):
        metodo = metodo.upper()
        if metodo not in METODOS_PERMITIDOS:
            raise ErroTrava(f"método {metodo} bloqueado")
        if urllib.parse.urlparse(url).netloc != self._host:
            raise ErroTrava("host fora do configurado")
        prefixo = f"{self.url_base}/{urllib.parse.quote(self.organizacao)}/{urllib.parse.quote(self.projeto)}/_apis/"
        if not url.startswith(prefixo):
            raise ErroTrava("organização/projeto fora do configurado")
        req = urllib.request.Request(url, data=corpo, method=metodo)
        req.add_header("Authorization", self._auth)
        req.add_header("Accept", "application/json")
        if corpo is not None:
            req.add_header("Content-Type", tipo)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                dados = r.read()
                self._continuacao = r.headers.get("x-ms-continuationtoken") or ""
        except urllib.error.HTTPError as e:
            detalhe = e.read().decode("utf-8", "replace")[:300]
            raise ErroApi(f"{metodo} {urllib.parse.urlparse(url).path}: HTTP {e.code} {detalhe}") from None
        return json.loads(dados) if dados else {}

    def _checar_wi(self, wi: int) -> None:
        if int(wi) not in self.liberados:
            raise ErroTrava(f"work item {wi} fora do plano")

    # ----- operações -----
    def work_item(self, wi: int) -> dict:
        self._checar_wi(wi)
        return self._req("GET", self._url(f"wit/workitems/{int(wi)}", **{"$expand": "relations"}))

    def enviar_anexo(self, nome: str, conteudo: bytes) -> str:
        url = self._url("wit/attachments", fileName=nome)
        resp = self._req("POST", url, conteudo, "application/octet-stream")
        if not resp.get("url"):
            raise ErroApi("anexo enviado sem url na resposta")
        return resp["url"]

    def ligar_anexos(self, wi: int, anexos: list[tuple[str, str]], comentario: str, rev: int | None = None) -> dict:
        """anexos: lista de (url, comentário do anexo). Uma única atualização com histórico.
        rev: trava de concorrência (a atualização falha se a Task mudou desde a leitura)."""
        self._checar_wi(wi)
        ops = [{"op": "test", "path": "/rev", "value": int(rev)}] if rev is not None else []
        ops += [
            {"op": "add", "path": "/relations/-", "value": {"rel": "AttachedFile", "url": url, "attributes": {"comment": c}}}
            for url, c in anexos
        ]
        if comentario:
            ops.append({"op": "add", "path": "/fields/System.History", "value": comentario})
        return self._req("PATCH", self._url(f"wit/workitems/{int(wi)}"), json.dumps(ops).encode(), "application/json-patch+json")

    def ligados(self, wi: int) -> list[dict]:
        """Itens ligados a um work item liberado, já com os campos. Só leitura; o que a conta não enxerga fica fora."""
        ids = [int(u) for r in self.work_item(wi).get("relations") or []
               if "/workitems/" in r["url"].lower() and (u := r["url"].rsplit("/", 1)[-1]).isdigit()]
        achados = []
        for i in range(0, len(ids), 200):  # limite da API por chamada
            url = self._url("wit/workitems", ids=",".join(map(str, ids[i:i + 200])), errorPolicy="omit")
            achados += [w for w in self._req("GET", url).get("value", []) if w]
        return achados

    def estados(self, tipo: str) -> list[str]:
        dados = self._req("GET", self._url(f"wit/workitemtypes/{urllib.parse.quote(tipo)}/states"))
        return [e["name"] for e in dados.get("value", [])]

    def atualizar(self, wi: int, campos: dict, rev: int) -> dict:
        """rev: se alguém mexeu no item depois da leitura, nada é gravado. Valor vazio limpa o campo."""
        self._checar_wi(wi)
        ops = [{"op": "test", "path": "/rev", "value": int(rev)}]
        ops += [{"op": "add", "path": f"/fields/{k}", "value": v} for k, v in campos.items()]
        return self._req("PATCH", self._url(f"wit/workitems/{int(wi)}"), json.dumps(ops).encode(), "application/json-patch+json")

    def _criar(self, tipo: str, campos: dict, relacoes: list[tuple[str, int]], **params) -> int:
        ops = [{"op": "add", "path": f"/fields/{k}", "value": v} for k, v in campos.items() if v not in ("", None)]
        ops += [{"op": "add", "path": "/relations/-",
                 "value": {"rel": rel, "url": self._url(f"wit/workItems/{int(wi)}").split("?")[0]}} for rel, wi in relacoes]
        url = self._url(f"wit/workitems/${urllib.parse.quote(tipo)}", **params)
        return int(self._req("POST", url, json.dumps(ops).encode(), "application/json-patch+json").get("id") or 0)

    def criar_item(self, tipo: str, campos: dict, relacoes: list[tuple[str, int]], so_validar: bool = False) -> int:
        """Só liga a work item liberado. so_validar: o Azure confere campos e regras e não grava nada."""
        for _, wi in relacoes:
            self._checar_wi(wi)
        if so_validar:
            return self._criar(tipo, campos, relacoes, validateOnly="true")
        novo = self._criar(tipo, campos, relacoes)
        self.liberados.add(novo)
        return novo


class AdoTestPlans(AdoCliente):
    """Test Plans com trava de plano: só o plano configurado é lido e gravado."""

    def __init__(self, url_base: str, organizacao: str, projeto: str, token: str, plano_id: int):
        super().__init__(url_base, organizacao, projeto, token, set())
        if not plano_id:
            raise ErroTrava("test_plans.plano_id é obrigatório")
        self.plano_id = int(plano_id)

    def __repr__(self) -> str:
        return f"AdoTestPlans({self.url_base}/{self.organizacao}/{self.projeto}, plano={self.plano_id})"

    def _api(self, metodo: str, caminho: str, corpo=None, versao: str = API):
        url = self._url(caminho)
        url = url.replace(f"api-version={API}", f"api-version={urllib.parse.quote(versao)}")
        return self._req(metodo, url, json.dumps(corpo).encode() if corpo is not None else None)

    def pontos(self, ids_casos: list[int]) -> list[dict]:
        if not ids_casos:
            return []
        dados = self._api("POST", "test/points", {"pointsFilter": {"testcaseIds": [int(i) for i in ids_casos]}},
                          f"{API}-preview.2")
        saida = []
        for p in (dados or {}).get("points", []):
            if int(((p.get("testPlan") or {}).get("id")) or 0) != self.plano_id:
                continue
            saida.append({"ponto": int(p["id"]), "caso_ado": int((p.get("testCase") or {}).get("id") or 0),
                          "configuracao": (p.get("configuration") or {}).get("name") or ""})
        return saida

    def criar_execucao(self, nome: str, pontos: list[int]) -> int:
        dados = self._api("POST", "test/runs", {"name": nome, "plan": {"id": str(self.plano_id)},
                                                "pointIds": [int(p) for p in pontos], "automated": False})
        return int(dados["id"])

    def resultados(self, run_id: int) -> list[dict]:
        return (self._api("GET", f"test/Runs/{int(run_id)}/results") or {}).get("value", [])

    def atualizar_resultados(self, run_id: int, itens: list[dict]) -> list[dict]:
        return (self._api("PATCH", f"test/Runs/{int(run_id)}/results", itens, f"{API}-preview.6") or {}).get("value", [])

    def anexar_resultado(self, run_id: int, resultado_id: int, nome: str, conteudo: bytes, comentario: str = "") -> dict:
        import base64 as b64
        return self._api("POST", f"test/Runs/{int(run_id)}/Results/{int(resultado_id)}/attachments",
                         {"stream": b64.b64encode(conteudo).decode(), "fileName": nome, "comment": comentario,
                          "attachmentType": "GeneralAttachment"}, f"{API}-preview.1")

    def anexos_resultado(self, run_id: int, resultado_id: int) -> list[dict]:
        return (self._api("GET", f"test/Runs/{int(run_id)}/Results/{int(resultado_id)}/attachments",
                          versao=f"{API}-preview.1") or {}).get("value", [])

    def finalizar(self, run_id: int) -> dict:
        return self._api("PATCH", f"test/Runs/{int(run_id)}", {"state": "Completed"})


    # ----- casos de teste (qa casos e qa importar) -----
    def ler(self, wi: int) -> dict:
        return self._req("GET", self._url(f"wit/workitems/{int(wi)}", **{"$expand": "relations"}))

    def ler_casos(self, ids: list[int]) -> list[dict]:
        """Na ordem pedida; recusa o que não for caso de teste."""
        achados = {}
        for i in range(0, len(ids), 200):  # limite da API por chamada
            lote = ",".join(str(int(x)) for x in ids[i:i + 200])
            for wi in self._req("GET", self._url("wit/workitems", ids=lote)).get("value", []):
                achados[int(wi["id"])] = wi
        outros = [i for i in ids if achados.get(i, {}).get("fields", {}).get("System.WorkItemType") != "Test Case"]
        if outros:
            raise ErroTrava(f"não são casos de teste: {', '.join(map(str, outros))}")
        return [achados[i] for i in ids]

    def casos_ligados(self, pbi: int) -> list[int]:
        return [int(r["url"].rsplit("/", 1)[-1]) for r in self.ler(pbi).get("relations") or []
                if r.get("rel") == "Microsoft.VSTS.Common.TestedBy-Forward"]

    def _suite(self, suite: int) -> str:
        return f"testplan/Plans/{self.plano_id}/Suites/{int(suite)}/TestCase"

    def casos_da_suite(self, suite: int) -> dict[int, str]:
        """ID -> título, todas as páginas."""
        casos, token = {}, ""
        while True:
            extra = {"continuationToken": token} if token else {}
            for v in self._req("GET", self._url(self._suite(suite), **extra)).get("value", []):
                casos[int(v["workItem"]["id"])] = v["workItem"].get("name", "")
            token = self._continuacao
            if not token:
                return casos

    def criar_caso(self, campos: dict, pbi: int) -> int:
        """Cria o caso já ligado à PBI (relação Tests)."""
        return self._criar("Test Case", campos, [("Microsoft.VSTS.Common.TestedBy-Reverse", pbi)])

    def por_na_suite(self, suite: int, caso: int, configuracoes: list[int]) -> None:
        item = {"workItem": {"id": int(caso)}}
        if configuracoes:  # sem isto, valem as configurações padrão da suíte
            item["pointAssignments"] = [{"configurationId": int(c)} for c in configuracoes]
        self._api("POST", self._suite(suite), [item])


def tamanhos_anexos(work_item: dict) -> dict[str, int]:
    return {(r.get("attributes") or {}).get("name"): int((r.get("attributes") or {}).get("resourceSize") or -1)
            for r in work_item.get("relations") or [] if r.get("rel") == "AttachedFile"}


def anexos_existentes(work_item: dict) -> list[str]:
    nomes = []
    for rel in work_item.get("relations") or []:
        if rel.get("rel") == "AttachedFile":
            nome = (rel.get("attributes") or {}).get("name")
            if nome:
                nomes.append(nome)
    return nomes
