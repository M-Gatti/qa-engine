"""qa promover, qa regressao e qa cobertura: o que já passou roda de novo todo dia (spec 0042). Nada é gravado no Azure.

<pasta_testes>/regressao.yaml:
    101: {desde: 2026-12-23, perfis: {docente: [CT-01, CT-02], aluno: [CT-01]}}
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime
from pathlib import Path

import yaml

from . import analise as an
from . import executar as ex
from . import relatorio as rl
from .config import Config, ErroConfig

ARQ_LISTA = "regressao.yaml"
_ID = re.compile(r"\b[A-Z]{2,5}-\d{2,4}\b")
_PASSOU = ("passou", "instavel")


def _arquivo(cfg: Config) -> Path:
    return cfg.raiz / cfg.pasta_testes / ARQ_LISTA


def ler_lista(cfg: Config) -> dict[str, dict]:
    arq = _arquivo(cfg)
    return {str(k): v for k, v in ((yaml.safe_load(arq.read_text(encoding="utf-8")) if arq.exists() else None) or {}).items()}


def _gravar_lista(cfg: Config, lista: dict[str, dict]) -> None:
    corpo = yaml.safe_dump(lista, allow_unicode=True, sort_keys=True, default_flow_style=None, width=200)
    _arquivo(cfg).write_text("# PBIs na regressão. Mantido pelo qa promover.\n" + corpo, encoding="utf-8")


def promover(cfg: Config, pbi: str) -> tuple[dict, dict[str, str]]:
    """(entrada gravada, casos que ficaram fora e por quê)."""
    pasta = ex.ultima_execucao(cfg, pbi)
    if not pasta:
        raise ErroConfig(f"sem execução de {pbi}: rode qa executar {pbi}")
    resumo = rl.ler(pasta / "relatorio.json")
    if not resumo.aprovado:
        raise ErroConfig(f"a última execução de {pbi} foi reprovada: só entra na regressão o que está passando")
    lista = ler_lista(cfg)
    entrada = lista.setdefault(pbi, {"desde": date.today().isoformat(), "perfis": {}})
    fora, passou = {}, False
    for c in resumo.casos:
        m = _ID.search(c.titulo)
        if not m or c.status not in _PASSOU:
            fora[f"{c.titulo} [{c.perfil}]"] = "pulado" if m else "sem ID no título"
            continue
        passou = True
        casos = entrada["perfis"].setdefault(c.perfil, [])  # soma: rodada parcial não tira o que já estava
        entrada["perfis"][c.perfil] = sorted({*casos, m.group(0)})
    if not passou:
        raise ErroConfig(f"nenhum caso de {pbi} passou de verdade na última execução")
    _gravar_lista(cfg, lista)
    return entrada, fora


def tirar(cfg: Config, pbi: str) -> None:
    lista = ler_lista(cfg)
    if pbi not in lista:
        raise ErroConfig(f"{pbi} não está na regressão")
    del lista[pbi]
    _gravar_lista(cfg, lista)


def _rodar_perfil(cfg: Config, pbi: str, nome: str, ids: list[str], pasta: Path) -> list[dict]:
    perfil = cfg.perfil(nome)

    def falha(caso: str, tipo: str, erro: str) -> dict:
        return {"pbi": pbi, "caso": caso, "perfil": nome, "status": "falhou", "tipo": tipo, "erro": erro}

    if ex.precisa_login(cfg, perfil) and not ex.sessao_valida(cfg, perfil.sessao) and ex.login(cfg, [perfil])[0] != 0:
        return [falha(i, "sessão/login", "login falhou") for i in ids]
    pasta.mkdir(parents=True)
    ex.executar_testes(cfg, pbi, [perfil], pasta, grep=ex._alternativa(ids))
    linhas, vistos = [], set()
    for c in rl.ler(pasta / "relatorio.json").casos:
        m = _ID.search(c.titulo)
        cid = m.group(0) if m else c.titulo
        vistos.add(cid)
        linhas.append(falha(cid, an.categorizar(c.erro_texto or c.erro), c.erro) if c.status == "falhou"
                      else {"pbi": pbi, "caso": cid, "perfil": nome, "status": c.status})
        linhas[-1]["ms"] = c.duracao_ms
    return linhas + [falha(i, "sumiu", "caso promovido que não rodou (renomeado, apagado ou filtrado)")
                     for i in ids if i not in vistos]


def _anterior(raiz: Path) -> dict[tuple, str]:
    rodadas = sorted(raiz.glob("*/resumo.json"))
    if not rodadas:
        return {}
    dados = json.loads(rodadas[-1].read_text(encoding="utf-8"))
    return {(r["pbi"], r["caso"], r["perfil"]): r["status"] for r in dados["resultados"]}


def rodar(cfg: Config, so: list[str] | None = None) -> tuple[dict, Path]:
    lista = ler_lista(cfg)
    fora = [p for p in so or [] if p not in lista]
    if fora:
        raise ErroConfig(f"fora da regressão: {', '.join(fora)} (use qa promover)")
    if not lista:
        raise ErroConfig("regressão vazia: feche uma PBI e rode qa promover <pbi>")
    raiz = cfg.dir_saida / "_regressao"
    antes = _anterior(raiz)
    pasta = raiz / datetime.now().strftime("%Y%m%d-%H%M%S")
    pasta.mkdir(parents=True)
    resultados = []
    for pbi in so or sorted(lista):
        for perfil, ids in lista[pbi]["perfis"].items():
            print(f"  {pbi} {perfil}: {len(ids)} caso(s)", flush=True)
            resultados += _rodar_perfil(cfg, pbi, perfil, ids, pasta / pbi / perfil)
    for r in resultados:
        if r["status"] == "falhou":
            r["nova"] = antes.get((r["pbi"], r["caso"], r["perfil"])) != "falhou"
    dados = {"inicio": pasta.name, "resultados": resultados}
    (pasta / "resumo.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    (pasta / "resumo.md").write_text("# Regressão " + pasta.name + "\n\n" + "\n".join(linhas(dados, 1000)) + "\n", encoding="utf-8")
    _junit(dados, pasta / "junit.xml")
    return dados, pasta


def linhas(dados: dict, maximo: int = 12) -> list[str]:
    res = dados["resultados"]
    falhas = sorted((r for r in res if r["status"] == "falhou"), key=lambda r: not r["nova"])
    pulados = sum(r["status"] == "pulado" for r in res)
    saida = [f"{'REPROVADA' if falhas else 'APROVADA'} | {sum(r['status'] in _PASSOU for r in res)}/{len(res)} passaram"
             + (f", {len(falhas)} falharam ({sum(r['nova'] for r in falhas)} nova(s))" if falhas else "")
             + (f", {pulados} pulados" if pulados else "")]
    saida += [f"  {'NOVA' if r['nova'] else 'já vinha'} {r['pbi']} {r['caso']} [{r['perfil']}] ({r['tipo']}): {r['erro'] or 'sem mensagem'}"
              for r in falhas[:maximo]]
    if len(falhas) > maximo:
        saida.append(f"  ... mais {len(falhas) - maximo} no resumo.md")
    return saida


def _junit(dados: dict, arq: Path) -> None:
    res = dados["resultados"]
    raiz = ET.Element("testsuite", name="regressao", tests=str(len(res)),
                      failures=str(sum(r["status"] == "falhou" for r in res)), skipped=str(sum(r["status"] == "pulado" for r in res)))
    for r in res:
        caso = ET.SubElement(raiz, "testcase", classname=r["pbi"], name=f"{r['caso']} [{r['perfil']}]", time=str(r.get("ms", 0) / 1000))
        if r["status"] == "falhou":
            ET.SubElement(caso, "failure", message=re.sub(r"[^\x20-\uFFFD]", " ", r["erro"]), type=r["tipo"])
        elif r["status"] == "pulado":
            ET.SubElement(caso, "skipped")
    ET.ElementTree(raiz).write(arq, encoding="utf-8", xml_declaration=True)


def cobertura(cfg: Config) -> dict[str, tuple[int, list[str]]]:
    """PBI -> (casos com ID no Azure, os que não têm teste). Só arquivos do PC."""
    from .casos import ARQ_IDS, ler_ids
    saida = {}
    for arq in sorted((cfg.raiz / cfg.pasta_testes).glob(f"*/{ARQ_IDS}")):
        pbi = arq.parent.name
        ids = ler_ids(cfg, pbi)
        testes = "\n".join(f.read_text(encoding="utf-8") for f in arq.parent.glob("*.spec.ts"))
        com_teste = set(re.findall(r"\btest(?:\.\w+)?\(\s*['\"`]([A-Z]{2,5}-\d{2,4})\b", testes))
        saida[pbi] = (len(ids), [i for i in sorted(ids) if i not in com_teste])
    return saida
