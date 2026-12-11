"""Análise das execuções: categoria de cada falha, histórico por PBI, instáveis, recorrentes e resumo do período."""
from __future__ import annotations

import html
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from .config import Config
from .relatorio import Resumo

# ordem importa: a primeira regra que casa define a categoria
CATEGORIAS: list[tuple[str, re.Pattern]] = [
    ("sessão/login", re.compile(r"login|/auth/|\.auth|\b401\b|\b403\b|unauthori[sz]ed|sess[aã]o|session|storageState", re.I)),
    ("rede/servidor", re.compile(r"net::ERR|ECONNREFUSED|ECONNRESET|ENOTFOUND|NS_ERROR|\b50[0-4]\b|Internal Server Error|Bad Gateway", re.I)),
    ("massa/dados", re.compile(r"\bmassa\b|n[aã]o foi criad|sem dados|no data|fixture.*not found", re.I)),
    ("elemento não encontrado", re.compile(
        r"waiting for (locator|getBy)|element\(s\) not found|resolved to 0 elements|strict mode violation|"
        r"toBeVisible|not attached|is not visible|Target (page|closed)", re.I)),
    ("asserção", re.compile(r"expect\(|\bExpected\b|toHave|toEqual|toBe|toContain|toMatch", re.I)),
    ("tempo esgotado", re.compile(r"Timeout \d+ ?ms exceeded|timed out|exceeded", re.I)),
]


# nomes de seletor e trechos de código não dizem o tipo do erro ("login-message-primary" não é falha de login)
_SELETORES = re.compile(r"(getBy\w+|locator\(|Locator:)[^\n]*|data-testid=[^\s]+")


def categorizar(erro: str) -> str:
    if not erro:
        return "outro"
    sem_seletor = _SELETORES.sub(" ", erro)
    for nome, padrao in CATEGORIAS:
        if padrao.search(sem_seletor):
            return nome
    return "outro"


# ---------- histórico ----------

def arquivo_historico(cfg: Config, pbi: str) -> Path:
    return cfg.dir_pbi(pbi) / "historico.jsonl"


def gravar_historico(cfg: Config, pbi: str, pasta_execucao: Path, resumo: Resumo) -> None:
    quando = datetime.strptime(pasta_execucao.name, "%Y%m%d-%H%M%S").isoformat(timespec="minutes")
    linhas = []
    for c in resumo.casos:
        linhas.append(json.dumps({
            "data": quando, "execucao": pasta_execucao.name, "pbi": pbi, "perfil": c.perfil, "teste": c.titulo,
            "status": c.status, "categoria": categorizar(c.erro_texto or c.erro) if c.status == "falhou" else "",
            "duracao_ms": c.duracao_ms,
            # primeira linha do erro, curta: o painel mostra o "último erro" sem guardar o stack inteiro
            "erro": (c.erro or (c.erro_texto or "").strip().splitlines()[0] if (c.erro or c.erro_texto) else "")[:200]
            if c.status in ("falhou", "instavel") else "",
        }, ensure_ascii=False))
    arq = arquivo_historico(cfg, pbi)
    arq.parent.mkdir(parents=True, exist_ok=True)
    with open(arq, "a", encoding="utf-8") as f:
        f.write("".join(l + "\n" for l in linhas))


def ler_historico(arq: Path) -> list[dict]:
    if not arq.exists():
        return []
    itens = []
    for linha in arq.read_text(encoding="utf-8").splitlines():
        try:
            itens.append(json.loads(linha))
        except json.JSONDecodeError:
            continue
    return itens


def _por_teste(itens: list[dict]) -> dict[tuple[str, str], list[dict]]:
    grupos: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for i in sorted(itens, key=lambda x: (x.get("data", ""), x.get("execucao", ""))):
        grupos[(i.get("perfil", ""), i.get("teste", ""))].append(i)
    return grupos


def instaveis(itens: list[dict], janela: int = 5) -> list[tuple[str, str]]:
    """Passou e falhou nas últimas execuções, ou passou só na repetição."""
    saida = []
    for chave, hist in _por_teste(itens).items():
        ult = [h["status"] for h in hist[-janela:]]
        if "instavel" in ult or ("falhou" in ult and ("passou" in ult)):
            saida.append(chave)
    return sorted(saida)


def recorrentes(itens: list[dict], vezes: int = 3) -> list[tuple[str, str, str]]:
    """Falhou nas últimas N execuções seguidas. Devolve (perfil, teste, categoria mais comum)."""
    saida = []
    for (perfil, teste), hist in _por_teste(itens).items():
        ult = hist[-vezes:]
        if len(ult) == vezes and all(h["status"] == "falhou" for h in ult):
            cat = Counter(h.get("categoria") or "outro" for h in ult).most_common(1)[0][0]
            saida.append((perfil, teste, cat))
    return sorted(saida)


# ---------- resumo do período ----------

def resumo_periodo(cfg: Config, dias: float = 1) -> tuple[list[str], dict]:
    limite = (datetime.now() - timedelta(days=dias)).isoformat(timespec="minutes")
    todos: list[dict] = []
    for arq in sorted(cfg.dir_saida.glob("*/historico.jsonl")):
        todos += ler_historico(arq)
    periodo = [i for i in todos if i.get("data", "") >= limite]
    execucoes = {(i["pbi"], i["execucao"]) for i in periodo}
    status = Counter(i["status"] for i in periodo)
    cats = Counter(i.get("categoria") or "outro" for i in periodo if i["status"] == "falhou")
    inst = instaveis(todos)
    rec = recorrentes(todos)
    ok = status["passou"] + status["instavel"]
    linhas = [f"qa resumo ({cfg.projeto}, últimos {dias:g} dia(s)): {len(execucoes)} execução(ões), "
              f"{len(periodo)} testes, {ok} passaram, {status['falhou']} falharam"]
    for pbi in sorted({i["pbi"] for i in periodo}):
        do_pbi = [i for i in periodo if i["pbi"] == pbi]
        ok_p = sum(i["status"] in ("passou", "instavel") for i in do_pbi)
        linhas.append(f"  {pbi}: {ok_p}/{len(do_pbi)}")
    if cats:
        linhas.append("  falhas por tipo: " + ", ".join(f"{c} {n}" for c, n in cats.most_common()))
    if inst:
        linhas.append(f"  instáveis ({len(inst)}): " + "; ".join(f"[{p}] {t[-50:]}" for p, t in inst[:4]))
    if rec:
        linhas.append(f"  falham sempre ({len(rec)}): " + "; ".join(f"[{p}] {t[-40:]} ({c})" for p, t, c in rec[:4]))
    dados = {"execucoes": len(execucoes), "testes": len(periodo), "passaram": ok, "falharam": status["falhou"],
             "categorias": dict(cats), "instaveis": inst, "recorrentes": rec,
             "pbis": sorted({i["pbi"] for i in periodo})}
    return linhas, dados


def gravar_resumo(cfg: Config, linhas: list[str], dados: dict) -> tuple[Path, Path]:
    cfg.dir_saida.mkdir(parents=True, exist_ok=True)
    md = cfg.dir_saida / "resumo.md"
    md.write_text("# " + linhas[0] + "\n\n" + "\n".join(f"- {l.strip()}" for l in linhas[1:]) + "\n", encoding="utf-8")
    h = cfg.dir_saida / "resumo.html"
    itens = "".join(f"<li>{html.escape(l.strip())}</li>" for l in linhas[1:])
    evid = []
    for pbi in dados.get("pbis", []):
        pasta = cfg.dir_pbi(pbi) / "evidencias"
        from .evidencias import arquivos_atuais
        for f in arquivos_atuais(pasta):
            evid.append(f'<li><a href="{html.escape(pbi)}/evidencias/{html.escape(f.name)}">{html.escape(f.name)}</a></li>')
    h.write_text(
        "<!doctype html><html lang='pt-BR'><meta charset='utf-8'><title>qa resumo</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:860px;margin:32px auto;padding:0 16px;line-height:1.5}"
        "h1{font-size:1.3rem}</style>"
        f"<h1>{html.escape(linhas[0])}</h1><ul>{itens}</ul>"
        + (f"<h2>Evidências</h2><ul>{''.join(evid)}</ul>" if evid else "")
        + f"<p><small>Gerado por qa-engine em {datetime.now():%d/%m/%Y %H:%M}</small></p></html>",
        encoding="utf-8")
    return md, h
