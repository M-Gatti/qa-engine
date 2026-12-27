"""Lê o relatório JSON do Playwright e devolve um resumo por perfil."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_CASO = re.compile(r"\bCT-\d+\b")
ID_CASO = re.compile(r"\b[A-Z]{2,5}-\d{2,4}\b")
PASSOU = ("passou", "instavel")


@dataclass
class Caso:
    titulo: str
    perfil: str
    status: str  # passou | falhou | pulado | instavel
    duracao_ms: int
    inicio: str
    erro: str = ""
    erro_texto: str = ""  # mensagem completa (sem ANSI), para classificar
    videos: list[str] = field(default_factory=list)
    prints: list[str] = field(default_factory=list)


@dataclass
class Resumo:
    casos: list[Caso]
    duracao_ms: int

    def por_perfil(self) -> dict[str, list[Caso]]:
        grupos: dict[str, list[Caso]] = {}
        for c in self.casos:
            grupos.setdefault(c.perfil, []).append(c)
        for lista in grupos.values():
            lista.sort(key=lambda c: c.inicio)
        return grupos

    @property
    def falhas(self) -> list[Caso]:
        return [c for c in self.casos if c.status == "falhou"]

    @property
    def aprovado(self) -> bool:
        return bool(self.casos) and not self.falhas

    def placar(self) -> str:
        n = len(self.casos)
        ok = sum(c.status in ("passou", "instavel") for c in self.casos)
        pul = sum(c.status == "pulado" for c in self.casos)
        txt = f"{ok}/{n} passaram"
        if self.falhas:
            txt += f", {len(self.falhas)} falharam"
        if pul:
            txt += f", {pul} pulados"
        return txt


def primeira_linha(texto: str) -> str:
    for linha in _ANSI.sub("", texto or "").splitlines():
        linha = linha.strip()
        if linha:
            return linha[:200]
    return ""


_STATUS = {"expected": "passou", "unexpected": "falhou", "flaky": "instavel", "skipped": "pulado"}


def _coletar(suite: dict, caminho: list[str], casos: list[Caso], base: Path, nivel: int = 0) -> None:
    titulo_suite = suite.get("title") or ""
    # a suíte de nível 0 é o arquivo; não entra no título
    novo_caminho = caminho + ([titulo_suite] if nivel > 0 and titulo_suite else [])
    for spec in suite.get("specs", []):
        titulo = " › ".join([*novo_caminho, spec.get("title", "")])
        for teste in spec.get("tests", []):
            resultados = teste.get("results") or []
            ultimo = resultados[-1] if resultados else {}
            bruto = ""
            if ultimo.get("error"):
                bruto = ultimo["error"].get("message", "")
            elif ultimo.get("errors"):
                bruto = ultimo["errors"][0].get("message", "")
            erro = primeira_linha(bruto)
            erro_texto = _ANSI.sub("", bruto or "")[:2000]
            videos, prints = [], []
            for a in ultimo.get("attachments", []):
                if not a.get("path"):
                    continue
                p = Path(a["path"])
                if not p.is_absolute():
                    p = base / p
                if a.get("name") == "video":
                    videos.append(str(p))
                elif (a.get("contentType") or "").startswith("image/"):
                    prints.append(str(p))
            casos.append(
                Caso(
                    titulo=titulo,
                    perfil=teste.get("projectName") or "",
                    status=_STATUS.get(teste.get("status"), teste.get("status") or "?"),
                    duracao_ms=int(sum(r.get("duration", 0) for r in resultados)),
                    inicio=ultimo.get("startTime", ""),
                    erro=erro,
                    erro_texto=erro_texto,
                    videos=videos,
                    prints=prints,
                )
            )
    for filha in suite.get("suites", []):
        _coletar(filha, novo_caminho, casos, base, nivel + 1)


def ler(caminho: Path) -> Resumo:
    dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    casos: list[Caso] = []
    for suite in dados.get("suites", []):
        _coletar(suite, [], casos, Path(caminho).parent)
    duracao = int((dados.get("stats") or {}).get("duration", 0))
    return Resumo(casos=casos, duracao_ms=duracao)


def nao_conferido(resumo: Resumo, casos: set[str], testes: str, perfis: list[str]) -> list[str]:
    """O que esta execução não prova. casos: IDs do casos.md; testes: texto dos .spec.ts; perfis: os da PBI."""
    com_teste = set(_CASO.findall(testes))
    rodaram = {i for c in resumo.casos if c.status != "pulado" for i in _CASO.findall(c.titulo)}
    fora = [p for p in perfis if p not in resumo.por_perfil()]
    pulados = [f"[{c.perfil}] {c.titulo[-60:]}" for c in resumo.casos if c.status == "pulado"]
    grupos = (("casos sem teste", sorted(casos - com_teste)), ("casos com teste que não rodaram", sorted((casos & com_teste) - rodaram)),
              ("perfis não rodados", fora), ("pulados", pulados))
    linhas = [f"    {nome} ({len(itens)}): " + ", ".join(itens[:6]) + (" ..." if len(itens) > 6 else "") for nome, itens in grupos if itens]
    return ["  não conferido:", *linhas] if linhas else []


def linhas_resumo(resumo: Resumo, max_falhas: int = 8) -> list[str]:
    linhas = []
    for perfil, casos in resumo.por_perfil().items():
        ok = sum(c.status in ("passou", "instavel") for c in casos)
        marca = "OK " if all(c.status != "falhou" for c in casos) else "FALHA"
        linhas.append(f"  {marca} {perfil:<14} {ok}/{len(casos)}")
    from .analise import categorizar
    for c in resumo.falhas[:max_falhas]:
        linhas.append(f"  x [{c.perfil}] {c.titulo} ({categorizar(c.erro_texto or c.erro)}): {c.erro or 'sem mensagem'}")
    if len(resumo.falhas) > max_falhas:
        linhas.append(f"  ... mais {len(resumo.falhas) - max_falhas} falha(s) no relatorio.json")
    return linhas
