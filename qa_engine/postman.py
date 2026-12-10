"""Endpoints e coleção do Postman (v2.1) a partir das chamadas que o qa explorar gravou (já limpas)."""
from __future__ import annotations

import json
import math
import re
import uuid
from urllib.parse import parse_qsl, urlsplit

ESQUEMA = "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}")
_ID = re.compile(r"^([A-Za-z]{0,3}\d{3,}|\d+)$")
_HASH = re.compile(r"^[0-9a-f]{16,}$", re.I)


def normalizar_caminho(caminho: str) -> str:
    """IDs do caminho viram :id, :uuid, :data ou :hash, para agrupar a mesma rota."""
    partes = []
    for s in caminho.split("/"):
        if _UUID.match(s):
            partes.append(":uuid")
        elif _DATA.match(s):
            partes.append(":data")
        elif _ID.match(s):
            partes.append(":id")
        elif _HASH.match(s):
            partes.append(":hash")
        elif re.fullmatch(r"<[^>]+>", s):
            partes.append(":" + re.sub(r"[^a-z0-9]+", "_", s.strip("<>").lower()).strip("_"))
        else:
            partes.append(s)
    return "/".join(partes) or "/"


_CANCELADA = re.compile(r"ERR_ABORTED|NS_BINDING_ABORTED|cancel", re.I)


def cancelada(c: dict) -> bool:
    """Envio cortado pelo navegador (troca de página, beacon de telemetria): não é erro do servidor."""
    return bool(_CANCELADA.search(c.get("falha") or ""))


_SLD_GENERICO = {"com", "org", "net", "gov", "edu", "ac", "co", "mil", "nom", "art", "blog", "app"}


def dominio_base(host: str) -> str:
    """faculdade.br de dev.app.faculdade.br; empresa.com.br de api.empresa.com.br; exemplo.com de x.exemplo.com."""
    partes = [p for p in host.split(":")[0].lower().split(".") if p]
    if len(partes) <= 2 or partes[-1].isdigit():
        return ".".join(partes)
    if len(partes[-1]) == 2 and partes[-2] in _SLD_GENERICO:
        return ".".join(partes[-3:])
    return ".".join(partes[-2:])


def do_app(host_url: str, base_url: str, hosts_app: list[str] | None = None) -> bool:
    """API do app (mesmo domínio do base_url ou listada em explorar.hosts_app; aceita *.dominio) ou de terceiro."""
    host = urlsplit(host_url).hostname or ""
    base = urlsplit(base_url).hostname or ""
    for padrao in hosts_app or []:
        p = padrao.lower().strip()
        if p.startswith("*.") and (host == p[2:] or host.endswith(p[1:])):
            return True
        if host == p:
            return True
    return bool(host) and dominio_base(host) == dominio_base(base)


def endpoints(chamadas: list[dict]) -> list[dict]:
    """Agrupa as chamadas por método + host + caminho normalizado."""
    grupos: dict[tuple, dict] = {}
    for c in chamadas:
        u = urlsplit(c.get("url", ""))
        host = f"{u.scheme}://{u.netloc}" if u.netloc else ""
        chave = (c.get("metodo", "GET"), host, normalizar_caminho(u.path))
        g = grupos.setdefault(chave, {
            "metodo": chave[0], "host": host, "caminho": chave[2], "chamadas": 0, "status": [], "ms": [],
            "estados": [], "falhas": [], "auth": set(), "exemplo": c, "query": u.query,
        })
        g["chamadas"] += 1
        if c.get("status") is not None and c["status"] not in g["status"]:
            g["status"].append(c["status"])
        if c.get("ms") is not None:
            g["ms"].append(c["ms"])
        if c.get("estado") and c["estado"] not in g["estados"]:
            g["estados"].append(c["estado"])
        if c.get("falha") and not cancelada(c):
            g["falhas"].append(c["falha"])
        g["auth"].update(c.get("auth") or [])
        # exemplo preferido: o que teve resposta com forma
        if not (g["exemplo"].get("resposta") or {}).get("forma") and (c.get("resposta") or {}).get("forma"):
            g["exemplo"] = c
    saida = []
    for g in grupos.values():
        ms = g.pop("ms")
        g["ms_medio"] = round(sum(ms) / len(ms)) if ms else None
        g["ms_max"] = max(ms) if ms else None
        g["auth"] = sorted(g["auth"])
        g["com_erro"] = any(s >= 400 for s in g["status"]) or bool(g["falhas"])
        saida.append(g)
    return sorted(saida, key=lambda x: (x["host"], x["caminho"], x["metodo"]))


def _vars_host(eps: list[dict], base_url: str) -> dict[str, str]:
    base = urlsplit(base_url)
    base_host = f"{base.scheme}://{base.netloc}"
    nomes: dict[str, str] = {}
    n = 0
    for e in eps:
        h = e["host"]
        if h in nomes:
            continue
        if h == base_host:
            nomes[h] = "baseUrl"
        else:
            n += 1
            nomes[h] = f"api_{n}"
    return nomes


def _corpo_de_forma(forma):
    if isinstance(forma, dict):
        return {k: _corpo_de_forma(v) for k, v in forma.items()}
    if isinstance(forma, list):
        return [_corpo_de_forma(forma[0])] if forma else []
    return {"string": "", "number": 0, "boolean": False, "null": None}.get(forma, "")


def _testes(e: dict) -> list[str]:
    status = [s for s in e["status"] if s is not None]
    linhas = []
    if status and all(s < 400 for s in status):
        esperado = status[0]
        linhas.append(f'pm.test("status {esperado} (observado no qa explorar)", () => pm.response.to.have.status({esperado}));')
    else:
        obs = ", ".join(str(s) for s in status) or "falha de rede"
        linhas.append(f'pm.test("status 2xx/3xx (observado: {obs})", () => pm.expect(pm.response.code).to.be.below(400));')
    resp = (e["exemplo"].get("resposta") or {})
    forma = resp.get("forma")
    if "json" in (resp.get("tipo") or ""):
        linhas.append('pm.test("resposta em JSON", () => pm.response.to.be.json);')
        if isinstance(forma, dict) and forma:
            chaves = json.dumps(sorted(forma)[:15], ensure_ascii=False)
            linhas.append(f'pm.test("chaves principais", () => pm.expect(pm.response.json()).to.include.all.keys({chaves}));')
        elif isinstance(forma, list):
            linhas.append('pm.test("lista", () => pm.expect(pm.response.json()).to.be.an("array"));')
    limite = max(2000, int(math.ceil((e.get("ms_max") or 0) * 3 / 100.0)) * 100)
    linhas.append(f'pm.test("tempo < {limite} ms", () => pm.expect(pm.response.responseTime).to.be.below({limite}));')
    return linhas


def _item(e: dict, var: str) -> dict:
    ex = e["exemplo"]
    u = urlsplit(ex.get("url", ""))
    segs = [s for s in e["caminho"].split("/") if s]
    variaveis, contagem = [], {}
    path = []
    for s in segs:
        if s.startswith(":"):
            nome = s[1:]
            contagem[nome] = contagem.get(nome, 0) + 1
            if contagem[nome] > 1:
                nome = f"{nome}{contagem[nome]}"
            variaveis.append({"key": nome, "value": "", "description": "exemplo removido pelo qa explorar; preencha"})
            path.append(":" + nome)
        else:
            path.append(s)
    query = [{"key": k, "value": v} for k, v in parse_qsl(u.query, keep_blank_values=True)]
    raw = "{{" + var + "}}/" + "/".join(path)
    if query:
        raw += "?" + "&".join(f"{q['key']}={q['value']}" for q in query)
    cabecalhos = []
    auth = None
    for k, v in (ex.get("cabecalhos") or {}).items():
        if k == "authorization" and v == "Bearer {{token}}":
            auth = {"type": "bearer", "bearer": [{"key": "token", "value": "{{token}}", "type": "string"}]}
            continue
        if k == "authorization" and v == "Basic {{basic}}":
            cabecalhos.append({"key": "Authorization", "value": v})
            continue
        cabecalhos.append({"key": k, "value": v})
    req: dict = {"method": e["metodo"], "header": cabecalhos,
                 "url": {"raw": raw, "host": ["{{" + var + "}}"], "path": path}}
    if query:
        req["url"]["query"] = query
    if variaveis:
        req["url"]["variable"] = variaveis
    if auth:
        req["auth"] = auth
    corpo = ex.get("corpo") or {}
    if corpo.get("tipo") == "json":
        dados = corpo.get("exemplo") if "exemplo" in corpo else _corpo_de_forma(corpo.get("forma"))
        req["body"] = {"mode": "raw", "raw": json.dumps(dados, ensure_ascii=False, indent=2),
                       "options": {"raw": {"language": "json"}}}
    elif corpo.get("tipo") == "formulario":
        req["body"] = {"mode": "urlencoded", "urlencoded": [{"key": c, "value": ""} for c in corpo.get("campos", [])]}
    desc = [f"Chamadas observadas: {e['chamadas']}. Status: {', '.join(map(str, e['status'])) or '-'}."]
    if e["estados"]:
        desc.append(f"Estados da tela: {', '.join(e['estados'])}.")
    if e.get("ms_medio") is not None:
        desc.append(f"Tempo médio: {e['ms_medio']} ms.")
    req["description"] = " ".join(desc)
    return {"name": f"{e['metodo']} {e['caminho']}", "request": req,
            "event": [{"listen": "test", "script": {"type": "text/javascript", "exec": _testes(e)}}]}


def colecao(eps: list[dict], nome: str, base_url: str, quando: str) -> tuple[dict, dict]:
    """Devolve (coleção, ambiente). Variáveis de credencial ficam vazias no ambiente."""
    hosts = _vars_host(eps, base_url)
    pastas: dict[str, list] = {}
    for e in eps:
        pastas.setdefault(e["host"], []).append(_item(e, hosts[e["host"]]))
    itens = []
    for host, its in pastas.items():
        itens.append({"name": f"{hosts[host]} ({urlsplit(host).netloc or 'sem host'})", "item": its})
    texto = json.dumps(itens, ensure_ascii=False)
    segredos = sorted(set(re.findall(r"\{\{([a-z0-9_]+)\}\}", texto)) - set(hosts.values()))
    col = {
        "info": {"_postman_id": str(uuid.uuid5(uuid.NAMESPACE_URL, nome)), "name": nome, "schema": ESQUEMA,
                 "description": f"Gerada pelo qa explorar em {quando}. Credenciais e dados pessoais foram removidos; "
                                f"preencha as variáveis no ambiente ({', '.join(segredos) or 'nenhuma'})."},
        "item": itens,
    }
    valores = [{"key": v, "value": h, "type": "default", "enabled": True} for h, v in hosts.items()]
    valores += [{"key": s, "value": "", "type": "secret", "enabled": True} for s in segredos]
    amb = {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, nome + "/ambiente")), "name": f"{nome} (ambiente)",
           "values": valores, "_postman_variable_scope": "environment"}
    return col, amb
