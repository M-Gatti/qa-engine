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
