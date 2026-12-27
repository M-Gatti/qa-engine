"""qa casos e qa importar: o casos.md da PBI no Azure Test Plans, e o caminho de volta (spec 0042).

Só vai para o Azure o caso que passou na última execução, em todos os perfis em que rodou.

Formato do casos.md (linhas fora destas chaves são anotação e não vão para o Azure):

    Suíte: home                 (antes do primeiro caso: vale para todos; dentro do caso: só para ele)
    ## CT-01 Título do caso
    - Título: Validar ...       (opcional: título no Azure, se for diferente)
    - Cobre: CA001, RGN002
    - Prioridade: 2             (opcional, 1 a 4)
    - Tags: smoke               (opcional)
    - Massa: dados usados       (opcional)
    - Passos:
      - Dado que ...
      - Quando ...
      - Então ...
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import executar as ex
from . import relatorio as rl
from .ado import AdoTestPlans, ErroTrava
from .config import Config, ErroConfig

ARQ_PLANO = "casos.json"
ARQ_IDS = "casos-ado.yaml"
ARQ_CASOS = "casos.md"

_TITULO = re.compile(r"^##\s+([A-Z]{2,5}-\d{2,4})\s*[:·-]?\s*(.*)$")
_CHAVE = re.compile(r"^(?:-\s+)?(Título|Suíte|Cobre|Massa|Prioridade|Tags|Passos)\s*:\s*(.*)$", re.I)
_PASSO = re.compile(r"^\s+(?:-|\d+[.)])\s+(.+)$")
_CONTA = re.compile(r"\{conta:([\w-]+)\}")


@dataclass
class CasoMd:
    id: str
    titulo: str
    suite: str = ""
    cobre: str = ""
    massa: str = ""
    prioridade: int = 2
    tags: str = ""
    passos: list[str] = field(default_factory=list)


def ler_md(texto: str) -> list[CasoMd]:
    casos: list[CasoMd] = []
    atual, suite_padrao, em_passos = None, "", False
    for linha in texto.splitlines():
        if linha.startswith("#"):
            em_passos = False
            m = _TITULO.match(linha)
            if m:
                atual = CasoMd(m.group(1), m.group(2).strip(), suite_padrao)
                casos.append(atual)
            elif linha.startswith("## "):
                atual = None  # seção que não é caso (Textos, Fora deste ciclo...)
            continue
        m = _CHAVE.match(linha)
        if m:
            chave, valor = m.group(1).lower(), m.group(2).strip().rstrip(".")
            em_passos = chave == "passos" and atual is not None
            if atual is None:
                if chave == "suíte" and not casos:
                    suite_padrao = valor
            elif chave == "título":
                atual.titulo = valor
            elif chave == "suíte":
                atual.suite = valor
            elif chave == "cobre":
                atual.cobre = valor
            elif chave == "massa":
                atual.massa = valor
            elif chave == "tags":
                atual.tags = "; ".join(t.strip() for t in re.split(r"[,;]", valor) if t.strip())
            elif chave == "prioridade":
                if valor not in ("1", "2", "3", "4"):
                    raise ErroConfig(f"{atual.id}: prioridade '{valor}' inválida (1 a 4)")
                atual.prioridade = int(valor)
            continue
        p = _PASSO.match(linha) if em_passos else None
        if p:
            atual.passos.append(p.group(1).strip())
        elif linha.strip():
            em_passos = False
    repetidos = sorted({c.id for c in casos if [x.id for x in casos].count(c.id) > 1})
    if repetidos:
        raise ErroConfig(f"ID repetido no {ARQ_CASOS}: {', '.join(repetidos)}")
    return casos


# ---------- passos: texto <-> XML do Test Case ----------

def _html(cfg: Config, texto: str) -> str:
    def conta(m: re.Match) -> str:
        p = cfg.perfil(m.group(1))
        valor = cfg.ambiente().get(p.usuario_env or "", "")
        if not valor:
            raise ErroConfig(f"{{conta:{p.nome}}}: perfil sem usuario_env ou variável vazia")
        return f"**{valor}**"
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(_CONTA.sub(conta, texto), quote=False))


def passos_xml(cfg: Config, passos: list[str]) -> str:
    raiz = ET.Element("steps", id="0", last=str(len(passos) + 1))
    for i, texto in enumerate(passos, 2):
        passo = ET.SubElement(raiz, "step", id=str(i), type="ActionStep")
        for conteudo in (_html(cfg, texto), "<BR/>"):
            ET.SubElement(passo, "parameterizedString", isformatted="true").text = f"<DIV><P>{conteudo}</P></DIV>"
        ET.SubElement(passo, "description")
    return ET.tostring(raiz, encoding="unicode")


def _texto(bruto: str) -> str:
    t = re.sub(r"</?(?:b|strong)>", "**", bruto or "", flags=re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).replace("****", "").strip()


def passos_de_xml(xml: str) -> list[str]:
    """Ação e, se houver, resultado esperado de cada passo."""
    saida = []
    for passo in ET.fromstring(xml).iter("step") if xml else []:
        textos = [_texto(p.text or "") for p in passo.findall("parameterizedString")]
        if textos and textos[0]:
            saida.append(textos[0])
        if len(textos) > 1 and textos[1]:
            saida.append(f"Resultado esperado: {textos[1]}")
    return saida


# ---------- publicar ----------

def ler_ids(cfg: Config, pbi: str) -> dict[str, int]:
    arq = ex.pasta_testes_pbi(cfg, pbi) / ARQ_IDS
    dados = yaml.safe_load(arq.read_text(encoding="utf-8")) if arq.exists() else None
    return {str(k).upper(): int(v) for k, v in (dados or {}).items() if v}


def _gravar_ids(cfg: Config, pbi: str, ids: dict[str, int]) -> None:
    linhas = ["# ID do caso -> ID do caso de teste no Azure. Mantido pelo qa casos e pelo qa importar."]
    arq = ex.pasta_testes_pbi(cfg, pbi) / ARQ_IDS
    arq.write_text("\n".join(linhas + [f"{k}: {v}" for k, v in sorted(ids.items())]) + "\n", encoding="utf-8")


def _norm(titulo: str) -> str:
    return re.sub(r"\s+", " ", titulo).strip().lower()


def _numero(pbi: str) -> int:
    if not pbi.isdigit():
        raise ErroConfig(f"'{pbi}' não é um número de PBI do Azure")
    return int(pbi)


def _sem_aprovacao(resumo: rl.Resumo, caso: str) -> str:
    """Por que o caso ainda não pode ir para o Azure; vazio se passou."""
    rodou = [c for c in resumo.casos if c.status != "pulado" and (m := rl.ID_CASO.search(c.titulo)) and m.group(0) == caso]
    if not rodou:
        return "não rodou na última execução"
    falhou = sorted({c.perfil for c in rodou if c.status not in rl.PASSOU})
    return f"não passou na última execução ({', '.join(falhou)})" if falhou else ""


def montar(cfg: Config, pbi: str, cli: AdoTestPlans) -> dict:
    arq = ex.pasta_testes_pbi(cfg, pbi) / ARQ_CASOS
    if not arq.exists():
        raise ErroConfig(f"não existe: {ex._rel(cfg, arq)}")
    execucao = ex.ultima_execucao(cfg, pbi)
    if not execucao:
        raise ErroConfig(f"sem execução de {pbi}: rode qa executar {pbi}")
    resumo = rl.ler(execucao / "relatorio.json")
    tp = cfg.ado.get("test_plans") or {}
    suites = {str(k).lower(): int(v) for k, v in (tp.get("suites") or {}).items()}
    configuracoes = [int(c) for c in tp.get("configuracao_ids") or []]
    ids, casos = ler_ids(cfg, pbi), ler_md(arq.read_text(encoding="utf-8"))
    campos_pbi = cli.ler(_numero(pbi))["fields"]

    itens, fora, na_suite = [], {}, {}
    for c in casos:
        suite = suites.get(c.suite.lower())
        if not c.passos:
            fora[c.id] = "sem passos"
        elif not c.suite:
            fora[c.id] = "sem suíte"
        elif not suite:
            fora[c.id] = f"suíte '{c.suite}' não está em ado.test_plans.suites"
        elif c.id not in ids and (motivo := _sem_aprovacao(resumo, c.id)):
            fora[c.id] = motivo
        if c.id in fora:
            continue
        if suite not in na_suite:
            na_suite[suite] = cli.casos_da_suite(suite)
        existentes = na_suite[suite]
        if c.id in ids and ids[c.id] in existentes:
            fora[c.id] = f"já publicado ({ids[c.id]})"
            continue
        igual = [i for i, t in existentes.items() if _norm(t) == _norm(c.titulo)]
        if c.id not in ids and igual:
            fora[c.id] = f"título igual ao caso {igual[0]} da suíte: se for o mesmo, ponha '{c.id}: {igual[0]}' no {ARQ_IDS}"
            continue
        item = {"caso": c.id, "titulo": c.titulo, "suite": suite, "configuracoes": configuracoes, "passos": c.passos,
                "id": ids.get(c.id)}  # com id: criado antes, mas não chegou a entrar na suíte
        item["campos"] = {
            "System.Title": c.titulo,
            "System.AreaPath": campos_pbi["System.AreaPath"],
            "System.IterationPath": campos_pbi["System.IterationPath"],
            "Microsoft.VSTS.Common.Priority": c.prioridade,
            "System.Tags": c.tags,
            "System.Description": f"<div>PBI #{pbi}" + (f" · Cobre: {_html(cfg, c.cobre)}" if c.cobre else "") + "</div>"
            + (f"<div>Massa: {_html(cfg, c.massa)}</div>" if c.massa else ""),
            "Microsoft.VSTS.TCM.Steps": passos_xml(cfg, c.passos),
        }
        itens.append(item)
    plano = {"pbi": pbi, "plano_id": cli.plano_id, "itens": itens}
    plano["hash"] = hashlib.sha256(json.dumps(plano, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
    plano["fora"] = fora
    return plano


def gravar(cfg: Config, plano: dict) -> Path:
    pasta = cfg.dir_pbi(plano["pbi"])
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / ARQ_PLANO).write_text(json.dumps({"hash": plano["hash"]}), encoding="utf-8")
    linhas = [f"# Casos para o Test Plans: PBI {plano['pbi']}", "", f"Plano {plano['plano_id']} · hash `{plano['hash']}`"]
    for i in plano["itens"]:
        linhas += ["", f"## {i['caso']} {i['titulo']}", f"Suíte {i['suite']}", ""]
        linhas += [f"{n}. {p}" for n, p in enumerate(i["passos"], 1)]
    if plano["fora"]:
        linhas += ["", "## Fora", ""] + [f"- {k}: {v}" for k, v in plano["fora"].items()]
    md = pasta / "casos-plano.md"
    md.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return md


def aplicar(cfg: Config, pbi: str, hash_aprovado: str, cli: AdoTestPlans) -> list[str]:
    arq = cfg.dir_pbi(pbi) / ARQ_PLANO
    if not arq.exists() or json.loads(arq.read_text(encoding="utf-8"))["hash"] != hash_aprovado:
        raise ErroTrava(f"hash aprovado ({hash_aprovado}) não é o do último plano. Rode qa casos {pbi} de novo")
    plano = montar(cfg, pbi, cli)
    if plano["hash"] != hash_aprovado:
        raise ErroTrava(f"os casos, a suíte ou o resultado mudaram desde a aprovação. Rode qa casos {pbi} de novo")
    if not plano["itens"]:
        raise ErroTrava("nada a publicar")
    ids = ler_ids(cfg, pbi)
    for i in plano["itens"]:
        if not i["id"]:
            i["id"] = ids[i["caso"]] = cli.criar_caso(i["campos"], _numero(pbi))
            _gravar_ids(cfg, pbi, ids)  # antes da suíte: se cair aqui, a próxima rodada não cria outro
        cli.por_na_suite(i["suite"], i["id"], i["configuracoes"])
    linhas = []
    for suite in dict.fromkeys(i["suite"] for i in plano["itens"]):
        dentro = cli.casos_da_suite(suite)
        for i in (x for x in plano["itens"] if x["suite"] == suite):
            ok = i["id"] in dentro
            linhas.append(f"  {'OK' if ok else 'x '} {i['caso']} -> caso {i['id']}" + ("" if ok else " DIVERGÊNCIA: não está na suíte"))
    return linhas


# ---------- importar ----------

def importar(cfg: Config, pbi: str, cli: AdoTestPlans, ids: list[int] | None = None,
             suite: int | None = None) -> tuple[Path | None, int, int]:
    """(arquivo gravado, novos, já mapeados). Só leitura no Azure."""
    pedidos = ids or (list(cli.casos_da_suite(suite)) if suite else cli.casos_ligados(_numero(pbi)))
    mapa = ler_ids(cfg, pbi)
    novos = [i for i in pedidos if i not in mapa.values()]
    if not novos:
        return None, 0, len(pedidos)
    pasta = ex.pasta_testes_pbi(cfg, pbi)
    arq = pasta / ARQ_CASOS
    usados = set(mapa) | {c.id for c in (ler_md(arq.read_text(encoding="utf-8")) if arq.exists() else [])}
    n, blocos = 0, []
    for wi in cli.ler_casos(novos):
        n += 1
        while f"CT-{n:02d}" in usados:
            n += 1
        cid, campos = f"CT-{n:02d}", wi["fields"]
        mapa[cid] = int(wi["id"])
        cobre = re.search(r"Cobre:\s*([^\n]+?)(?=\s*(?:Massa:|Conta|$))", _texto(campos.get("System.Description", "")))
        blocos.append("\n".join([f"## {cid} {campos['System.Title']}", f"- Cobre: {cobre.group(1) if cobre else ''}",
                                 "- Passos:"] + [f"  - {p}" for p in passos_de_xml(campos.get("Microsoft.VSTS.TCM.Steps", ""))]))
    pasta.mkdir(parents=True, exist_ok=True)
    if arq.exists():
        arq = pasta / "casos-importados.md"  # casos.md nunca é sobrescrito
    anterior = arq.read_text(encoding="utf-8").rstrip() if arq.exists() else f"# Casos: PBI {pbi} (vindos do Test Plans)"
    arq.write_text("\n\n".join([anterior, *blocos]) + "\n", encoding="utf-8")
    _gravar_ids(cfg, pbi, mapa)
    return arq, len(blocos), len(pedidos) - len(novos)
