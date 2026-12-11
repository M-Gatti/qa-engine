"""qa registrar: resultado da última execução no Azure Test Plans, com plano, hash e leitura de volta.

Um resultado por caso de teste do ADO (o ID do caso vem do título do teste, ex.: "CT-01 ..."):
Failed se falhou em algum perfil, Passed se passou em todos. Passed sem evidência não é publicado.
Evidência de cada resultado: o PDF de resumo da PBI e os prints do caso em cada perfil.
"""
from __future__ import annotations

import glob
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

import yaml

from . import executar as ex
from . import relatorio as rl
from .ado import AdoTestPlans, ErroTrava
from .config import Config, ErroConfig

ARQ_PLANO = "registro.json"


def _cfg_tp(cfg: Config) -> dict:
    tp = (cfg.ado or {}).get("test_plans") or {}
    if not tp.get("plano_id"):
        raise ErroConfig("defina ado.test_plans.plano_id no qa.config.yaml")
    return tp


def cliente(cfg: Config) -> AdoTestPlans:
    ado, tp = cfg.ado or {}, _cfg_tp(cfg)
    token = cfg.ambiente().get(ado.get("pat_env", "ADO_PAT"), "")
    if not token:
        raise ErroConfig(f"variável {ado.get('pat_env', 'ADO_PAT')} vazia")
    return AdoTestPlans(ado.get("url_base", "https://dev.azure.com"), ado.get("organizacao", ""),
                        ado.get("projeto", ""), token, int(tp["plano_id"]))


def carregar_mapa(cfg: Config, pbi: str) -> dict[str, int]:
    """ID do caso -> ID do caso de teste no ADO. Fontes: <pasta_testes>/<pbi>/casos-ado.yaml (CT-01: 123)
    e/ou arquivos do projeto configurados em ado.test_plans.mapa (mesmo formato do kit 0007)."""
    mapa: dict[str, int] = {}
    simples = ex.pasta_testes_pbi(cfg, pbi) / "casos-ado.yaml"
    if simples.exists():
        for k, v in (yaml.safe_load(simples.read_text(encoding="utf-8")) or {}).items():
            if v:
                mapa[str(k).upper()] = int(v)
    m = _cfg_tp(cfg).get("mapa") or {}
    if m.get("arquivos"):
        lista, cid, cado = m.get("lista"), m.get("chave_id", "id"), m.get("chave_ado", "ado_id")
        for arq in sorted(glob.glob(str(cfg.raiz / m["arquivos"]))):
            dados = yaml.safe_load(Path(arq).read_text(encoding="utf-8")) or {}
            itens = dados.get(lista, []) if (lista and isinstance(dados, dict)) else dados
            for item in itens or []:
                if isinstance(item, dict) and item.get(cid) and item.get(cado):
                    mapa[str(item[cid]).upper()] = int(item[cado])
    return mapa


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def montar(cfg: Config, pbi: str, cli: AdoTestPlans) -> dict:
    tp = _cfg_tp(cfg)
    padrao = re.compile(tp.get("padrao_id_caso", r"\b[A-Z]{2,5}-\d{2,4}\b"))
    configuracao = tp.get("configuracao", "")
    pasta = ex.ultima_execucao(cfg, pbi)
    if not pasta:
        raise ErroConfig(f"sem execução de {pbi}: rode qa executar {pbi}")
    resumo = rl.ler(pasta / "relatorio.json")
    mapa = carregar_mapa(cfg, pbi)
    from .evidencias import arquivos_atuais
    pdfs = sorted(p for p in arquivos_atuais(cfg.dir_pbi(pbi) / "evidencias") if p.suffix == ".pdf")

    por_caso: dict[str, list] = {}
    sem_id = []
    for c in resumo.casos:
        m = padrao.search(c.titulo)
        if not m:
            sem_id.append(c.titulo)
            continue
        por_caso.setdefault(m.group(0).upper(), []).append(c)

    sem_mapa = sorted(k for k in por_caso if k not in mapa)
    pontos = cli.pontos([mapa[k] for k in por_caso if k in mapa])
    itens, sem_ponto, ambiguos, sem_evidencia, pulados = [], [], [], [], []
    for caso_id in sorted(k for k in por_caso if k in mapa):
        casos = por_caso[caso_id]
        if all(c.status == "pulado" for c in casos):
            pulados.append(caso_id)
            continue
        candidatos = [p for p in pontos if p["caso_ado"] == mapa[caso_id]
                      and (not configuracao or p["configuracao"].upper() == configuracao.upper())]
        if not candidatos:
            sem_ponto.append(caso_id)
            continue
        if len(candidatos) > 1:
            ambiguos.append(caso_id)
            continue
        falhou = [c for c in casos if c.status == "falhou"]
        resultado = "Failed" if falhou else "Passed"
        arquivos = list(dict.fromkeys(Path(p).resolve() for c in casos for p in c.prints if Path(p).exists())) + pdfs
        if resultado == "Passed" and not arquivos:
            sem_evidencia.append(caso_id)
            continue
        comentario = (f"{caso_id}: " + "; ".join(f"{c.perfil} {c.status}" for c in casos)
                      + (f" | erro: {falhou[0].erro[:200]}" if falhou else ""))
        itens.append({"caso": caso_id, "caso_ado": mapa[caso_id], "ponto": candidatos[0]["ponto"],
                      "resultado": resultado, "comentario": comentario,
                      "arquivos": [{"caminho": str(a), "nome": a.name, "bytes": a.stat().st_size, "sha256": _sha(a)}
                                   for a in arquivos]})
    conteudo = {"pbi": pbi, "plano_id": cli.plano_id, "execucao": pasta.name,
                "nome": tp.get("nome_execucao", "Execução automatizada {pbi} {data}").format(
                    pbi=pbi, data=datetime.strptime(pasta.name, "%Y%m%d-%H%M%S").strftime("%d/%m/%Y %H:%M")),
                "itens": [{k: (v if k != "arquivos" else [{x: a[x] for x in ("nome", "bytes", "sha256")} for a in v])
                           for k, v in i.items()} for i in itens]}
    conteudo["hash"] = hashlib.sha256(json.dumps(conteudo, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
    conteudo["_arquivos"] = {i["caso"]: [a["caminho"] for a in i["arquivos"]] for i in itens}
    conteudo["fora"] = {"sem_id_no_titulo": sem_id, "sem_mapa": sem_mapa, "sem_ponto": sem_ponto,
                        "ambiguos": ambiguos, "sem_evidencia": sem_evidencia, "pulados": pulados}
    return conteudo


def gravar(cfg: Config, plano: dict) -> Path:
    arq = cfg.dir_pbi(plano["pbi"]) / ARQ_PLANO
    arq.write_text(json.dumps(plano, ensure_ascii=False, indent=2), encoding="utf-8")
    md = arq.with_suffix(".md")
    linhas = [f"# Registro no Test Plans - PBI {plano['pbi']}", "", f"- Plano: {plano['plano_id']}",
              f"- Execução: {plano['nome']}", f"- Hash: `{plano['hash']}`", "",
              "| Caso | Caso no ADO | Ponto | Resultado | Anexos |", "|---|---|---|---|---|"]
    for i in plano["itens"]:
        linhas.append(f"| {i['caso']} | {i['caso_ado']} | {i['ponto']} | {i['resultado']} | {len(i['arquivos'])} |")
    for k, v in plano["fora"].items():
        if v:
            linhas.append(f"\nFora do registro ({k.replace('_', ' ')}): {', '.join(v)}")
    md.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return md


def aplicar(cfg: Config, pbi: str, hash_aprovado: str, cli: AdoTestPlans) -> list[str]:
    arq = cfg.dir_pbi(pbi) / ARQ_PLANO
    if not arq.exists():
        raise ErroConfig(f"sem plano de registro: rode qa registrar {pbi}")
    gravado = json.loads(arq.read_text(encoding="utf-8"))
    if gravado.get("hash") != hash_aprovado:
        raise ErroTrava(f"hash aprovado ({hash_aprovado}) não é o do plano gravado ({gravado.get('hash')})")
    if gravado.get("aplicado"):
        raise ErroTrava(f"este registro já foi aplicado (Test Run {gravado['aplicado']['run']})")
    novo = montar(cfg, pbi, cli)
    if novo["hash"] != hash_aprovado:
        raise ErroTrava("o registro mudou desde a aprovação (execução, evidência, mapa ou pontos). Rode qa registrar de novo.")
    if not novo["itens"]:
        raise ErroTrava("nada a registrar")
    run = cli.criar_execucao(novo["nome"], [i["ponto"] for i in novo["itens"]])
    criados = {int(r.get("testPoint", {}).get("id") or 0): r for r in cli.resultados(run)}
    atualizar = []
    for i in novo["itens"]:
        r = criados.get(i["ponto"])
        if not r:
            raise ErroTrava(f"ponto {i['ponto']} não apareceu na Test Run {run}")
        atualizar.append({"id": r["id"], "outcome": i["resultado"], "state": "Completed", "comment": i["comentario"][:1000]})
    cli.atualizar_resultados(run, atualizar)
    por_ponto = {i["ponto"]: i for i in novo["itens"]}
    for r in atualizar:
        ponto = next(p for p, x in criados.items() if x["id"] == r["id"])
        for caminho in novo["_arquivos"][por_ponto[ponto]["caso"]]:
            cli.anexar_resultado(run, r["id"], Path(caminho).name, Path(caminho).read_bytes(), por_ponto[ponto]["caso"])
    cli.finalizar(run)

    # leitura de volta
    linhas, divergencias = [], 0
    depois = {int(r.get("testPoint", {}).get("id") or 0): r for r in cli.resultados(run)}
    for i in novo["itens"]:
        r = depois.get(i["ponto"], {})
        anexos = cli.anexos_resultado(run, r.get("id", 0)) if r else []
        ok = r.get("outcome") == i["resultado"] and len(anexos) >= len(i["arquivos"])
        divergencias += not ok
        linhas.append(f"  {'OK' if ok else 'x '} {i['caso']} {i['resultado']} ({len(anexos)} anexo(s))")
    if divergencias:
        linhas.append(f"  DIVERGÊNCIA: {divergencias} resultado(s) não conferem na Test Run {run}")
    gravado["aplicado"] = {"run": run, "divergencias": divergencias}
    arq.write_text(json.dumps(gravado, ensure_ascii=False, indent=2), encoding="utf-8")
    return [f"Test Run {run}: {len(novo['itens'])} resultado(s)"] + linhas
