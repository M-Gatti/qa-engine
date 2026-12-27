"""qa fechar <pbi>: comentário, estado e responsável da Task de QA e da PBI, com plano, hash e leitura de volta.

O que muda em cada item vem de ado.fechar no qa.config.yaml:

    fechar:
      task: {estado: <estado>, comentario: true}     # Task de QA primeiro
      pbi: {estado: <estado>, responsavel: ""}       # "" tira o responsável; sem a chave, ele continua

O comentário é o texto de <pasta_testes>/<pbi>/comentario.md: linha com "- " vira tópico e #123 vira link."""
from __future__ import annotations

import html
import json
import re
import urllib.parse
from pathlib import Path

from . import executar as ex
from . import plano as pl
from . import relatorio as rl
from .ado import AdoCliente, ErroApi, ErroTrava, anexos_existentes
from .config import Config, ErroConfig

ARQ_COMENTARIO = "comentario.md"
ORDEM = ("task", "pbi")  # a PBI só muda se a Task mudou
CHAVES = {"estado", "responsavel", "comentario"}
_ITEM = re.compile(r"#(\d{3,})\b")


def _regras(cfg: Config) -> dict:
    regras = (cfg.ado or {}).get("fechar") or {}
    if not regras or set(regras) - set(ORDEM):
        raise ErroConfig("defina ado.fechar no qa.config.yaml com 'task' e/ou 'pbi'")
    for alvo, r in regras.items():
        if not r or set(r) - CHAVES:
            raise ErroConfig(f"ado.fechar.{alvo} aceita só: {', '.join(sorted(CHAVES))}")
    return regras


def _pessoa(campos: dict, chave: str = "displayName") -> str:
    p = campos.get("System.AssignedTo") or ""
    return p.get(chave, "") if isinstance(p, dict) else p


def _responsavel_e(campos: dict, nome: str) -> bool:
    if not nome:
        return not campos.get("System.AssignedTo")
    return nome.lower() in (_pessoa(campos).lower(), _pessoa(campos, "uniqueName").lower())


def _html(cli: AdoCliente, texto: str) -> str:
    base = f"{cli.url_base}/{urllib.parse.quote(cli.organizacao)}/{urllib.parse.quote(cli.projeto)}/_workitems/edit/"

    def linha(t: str) -> str:
        return _ITEM.sub(lambda m: f'<a href="{base}{m[1]}" data-vss-mention="version:1.0">#{m[1]}</a>', html.escape(t, quote=False))
    saida, lista = [], []
    for t in [*texto.strip().splitlines(), ""]:
        if t.startswith("- "):
            lista.append(f"<li>{linha(t[2:])}</li>")
            continue
        if lista:
            saida.append(f"<ul>{''.join(lista)}</ul>")
            lista = []
        if t.strip():
            saida.append(f"<div>{linha(t)}</div>")
    return "".join(saida)


def _publicados(cfg: Config, pbi: str) -> dict:
    """work item -> hash do último comentário publicado por aqui."""
    arq = cfg.dir_pbi(pbi) / "comentados.json"
    return json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else {}


def _conferir_task(cfg: Config, cli: AdoCliente, wi: dict, pbi: int, bloqueios: list[str], avisos: list[str]) -> None:
    f, tipo, prefixo = wi["fields"], cfg.ado.get("tipo_task", "Task"), cfg.ado.get("prefixo_titulo", "")
    if f.get("System.WorkItemType") != tipo:
        bloqueios.append(f"work item {wi['id']} é '{f.get('System.WorkItemType')}', esperava '{tipo}'")
    elif prefixo and not f.get("System.Title", "").startswith(prefixo):
        bloqueios.append(f"título da Task não começa com '{prefixo}'")
    if not anexos_existentes(wi):
        bloqueios.append(f"a Task {wi['id']} não tem evidência anexada")
    if wi["id"] not in [w["id"] for w in cli.ligados(pbi)]:
        avisos.append(f"a Task {wi['id']} não está ligada à PBI {pbi}: confira o número")


def _mudancas(cli: AdoCliente, regra: dict, campos: dict, bloqueios: list[str]) -> dict:
    """Só o que ainda não está como a configuração pede."""
    muda, estado, tipo = {}, str(regra.get("estado") or ""), campos.get("System.WorkItemType", "")
    if estado and estado != campos.get("System.State"):
        existem = cli.estados(tipo)
        if estado not in existem:
            bloqueios.append(f"estado '{estado}' não existe em {tipo}. Existem: {', '.join(existem)}")
        muda["System.State"] = estado
    if "responsavel" in regra and not _responsavel_e(campos, novo := str(regra["responsavel"] or "")):
        muda["System.AssignedTo"] = novo
    return muda


def montar(cfg: Config, pbi: str, task: int | None = None) -> tuple[dict, AdoCliente]:
    regras = _regras(cfg)
    if not pbi.isdigit():
        raise ErroConfig(f"'{pbi}' não é um número de PBI do Azure")
    if "task" in regras and not task:
        if not (cfg.dir_pbi(pbi) / "plano.json").exists():
            raise ErroConfig("informe --task <id da Task de QA>")
        task = pl.task_do_plano(cfg, pbi)
    ids = {"task": int(task or 0), "pbi": int(pbi)}
    bloqueios, avisos, texto = [], [], ""
    if any(r.get("comentario") for r in regras.values()):
        arq = ex.pasta_testes_pbi(cfg, pbi) / ARQ_COMENTARIO
        texto = arq.read_text(encoding="utf-8").strip() if arq.exists() else ""
        if not texto:
            bloqueios.append(f"falta o comentário em {ex._rel(cfg, arq)}")
        if citadas := pl.cita_ferramenta(cfg, texto):
            bloqueios.append(f"o comentário cita {', '.join(citadas)} (ado.nao_citar)")
    citados = [int(x) for x in dict.fromkeys(_ITEM.findall(texto))]
    cli = pl.cliente(cfg, *(ids[a] for a in regras), int(pbi), *citados)
    marca, publicados = pl.hash_de({"texto": texto}), _publicados(cfg, pbi)

    itens = []
    for alvo in (a for a in ORDEM if a in regras):
        wi = cli.work_item(ids[alvo])
        f = wi["fields"]
        if alvo == "task":
            _conferir_task(cfg, cli, wi, int(pbi), bloqueios, avisos)
        muda = _mudancas(cli, regras[alvo], f, bloqueios)
        itens.append({"alvo": alvo, "id": ids[alvo], "tipo": f.get("System.WorkItemType", ""), "titulo": f.get("System.Title", ""), "muda": muda,
                      "estado": f.get("System.State", ""), "responsavel": _pessoa(f),
                      "comentar": bool(regras[alvo].get("comentario") and texto and publicados.get(str(ids[alvo])) != marca)})
    execucao = ex.ultima_execucao(cfg, pbi)
    if execucao and not rl.ler(execucao / "relatorio.json").aprovado:
        avisos.append("a última execução desta PBI está REPROVADA")
    plano = {"pbi": pbi, "itens": itens, "comentario": texto}
    plano["hash"] = pl.hash_de(plano)
    plano.update(bloqueios=bloqueios, avisos=avisos, marca=marca, citados=[
        f"#{i}: {(c := cli.work_item(i)['fields']).get('System.WorkItemType', '')} {c.get('System.Title', '')}" for i in citados])
    return plano, cli


def _plano(cfg: Config, pbi: str) -> Path:
    return cfg.dir_pbi(pbi) / "fechamento.json"


def planejar(cfg: Config, pbi: str, task: int | None = None) -> dict:
    plano, _ = montar(cfg, pbi, task)
    arq = _plano(cfg, pbi)
    arq.parent.mkdir(parents=True, exist_ok=True)
    alvo = next((i["id"] for i in plano["itens"] if i["alvo"] == "task"), None)
    arq.write_text(json.dumps({"hash": plano["hash"], "task": alvo}), encoding="utf-8")
    return plano


def aplicar(cfg: Config, pbi: str, hash_aprovado: str) -> list[str]:
    arq = _plano(cfg, pbi)
    pl.conferir_hash(arq, hash_aprovado, f"qa fechar {pbi}")
    plano, cli = montar(cfg, pbi, json.loads(arq.read_text(encoding="utf-8"))["task"])
    if plano["hash"] != hash_aprovado:
        raise ErroTrava(f"o comentário, a Task ou a PBI mudou desde a aprovação. Rode qa fechar {pbi} de novo")
    if plano["bloqueios"]:
        raise ErroTrava("fechamento bloqueado: " + "; ".join(plano["bloqueios"]))
    linhas = []
    for i in plano["itens"]:
        if not i["muda"] and not i["comentar"]:
            linhas.append(f"  =  {i['alvo']} {i['id']}: já estava assim")
            continue
        campos = {**i["muda"], **({"System.History": _html(cli, plano["comentario"])} if i["comentar"] else {})}
        try:
            cli.atualizar(i["id"], campos, cli.work_item(i["id"])["rev"])
        except ErroApi as e:
            linhas.append(f"  x  {i['alvo']} {i['id']}: DIVERGÊNCIA, não mudou: {e}")
            break  # a PBI não anda se a Task não fechou
        if i["comentar"]:
            (cfg.dir_pbi(pbi) / "comentados.json").write_text(
                json.dumps({**_publicados(cfg, pbi), str(i["id"]): plano["marca"]}), encoding="utf-8")
        f = cli.work_item(i["id"])["fields"]  # leitura de volta
        difere = [k for k, v in i["muda"].items()
                  if not (_responsavel_e(f, v) if k == "System.AssignedTo" else f.get(k) == v)]
        linhas.append(f"  {'x ' if difere else 'OK'} {i['alvo']} {i['id']}: {f.get('System.State', '')} | "
                      f"responsável: {_pessoa(f) or 'ninguém'}{' | comentário publicado' if i['comentar'] else ''}"
                      + (f" DIVERGÊNCIA em {', '.join(difere)}" if difere else ""))
        if difere:
            break
    return linhas
