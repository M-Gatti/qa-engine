"""Roda o Playwright (login e testes) com saída em arquivo e resumo curto."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from .config import Config, Perfil

PONTEIRO_ULTIMA = "ultima.txt"


def _npx() -> str:
    return shutil.which("npx") or shutil.which("npx.cmd") or "npx"


def _qa_run(cfg: Config, modo: str, perfis: list[Perfil], saida: Path, pbi: str | None = None) -> str:
    return json.dumps(
        {
            "modo": modo,
            "pbi": pbi,
            "perfis": [{"nome": p.nome, "usuario_env": p.usuario_env, "senha_env": p.senha_env} for p in perfis],
            "saida": str(saida),
            "base_url": cfg.base_url,
            "canal": cfg.canal,
            "pasta_testes": cfg.pasta_testes,
            "auth_dir": str(cfg.dir_auth),
        }
    )


def rodar_playwright(cfg: Config, modo: str, perfis: list[Perfil], saida: Path, log: Path,
                     pbi: str | None = None, headed: bool = False, extra: list[str] | None = None) -> int:
    saida.mkdir(parents=True, exist_ok=True)
    amb = cfg.ambiente()
    amb["QA_RUN"] = _qa_run(cfg, modo, perfis, saida, pbi)
    amb.setdefault("FORCE_COLOR", "0")
    cmd = [_npx(), "playwright", "test", "-c", str(cfg.raiz / "playwright.config.ts")]
    if headed:
        cmd.append("--headed")
    cmd += extra or []
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"\n$ {' '.join(cmd)}  [{datetime.now():%Y-%m-%d %H:%M:%S}]\n")
        f.flush()
        proc = subprocess.run(cmd, cwd=cfg.raiz, env=amb, stdout=f, stderr=subprocess.STDOUT)
    return proc.returncode


# ---------- sessões ----------

def idade_sessao_h(cfg: Config, perfil: str) -> float | None:
    arq = cfg.dir_auth / f"{perfil}.json"
    if not arq.exists():
        return None
    return (time.time() - arq.stat().st_mtime) / 3600


def sessao_valida(cfg: Config, perfil: str) -> bool:
    idade = idade_sessao_h(cfg, perfil)
    return idade is not None and idade < cfg.sessao_validade_horas


def login(cfg: Config, perfis: list[Perfil], forcar: bool = False, headed: bool = False) -> tuple[int, list[str]]:
    linhas: list[str] = []
    pendentes = [p for p in perfis if forcar or not sessao_valida(cfg, p.nome)]
    for p in perfis:
        if p not in pendentes:
            linhas.append(f"  OK {p.nome:<14} sessão válida ({idade_sessao_h(cfg, p.nome):.1f}h)")
    if not pendentes:
        return 0, linhas
    saida = cfg.dir_saida / "_login"
    log = saida / "login.log"
    saida.mkdir(parents=True, exist_ok=True)
    antes = {p.nome: (cfg.dir_auth / f"{p.nome}.json").stat().st_mtime if (cfg.dir_auth / f"{p.nome}.json").exists() else 0
             for p in pendentes}
    codigo = rodar_playwright(cfg, "login", pendentes, saida, log, headed=headed)
    for p in pendentes:
        arq = cfg.dir_auth / f"{p.nome}.json"
        novo = arq.exists() and arq.stat().st_mtime > antes[p.nome]
        linhas.append(f"  {'OK' if novo else 'x '} {p.nome:<14} {'login feito' if novo else 'login falhou'}")
    if codigo != 0:
        linhas.append(f"  log: {_rel(cfg, log)}")
    return (0 if codigo == 0 else 1), linhas


# ---------- execuções ----------

def nova_pasta_execucao(cfg: Config, pbi: str) -> Path:
    pasta = cfg.dir_pbi(pbi) / datetime.now().strftime("%Y%m%d-%H%M%S")
    pasta.mkdir(parents=True, exist_ok=True)
    (cfg.dir_pbi(pbi) / PONTEIRO_ULTIMA).write_text(pasta.name, encoding="utf-8")
    return pasta


def ultima_execucao(cfg: Config, pbi: str) -> Path | None:
    ponteiro = cfg.dir_pbi(pbi) / PONTEIRO_ULTIMA
    if not ponteiro.exists():
        return None
    pasta = cfg.dir_pbi(pbi) / ponteiro.read_text(encoding="utf-8").strip()
    return pasta if (pasta / "relatorio.json").exists() else None


def pasta_testes_pbi(cfg: Config, pbi: str) -> Path:
    return cfg.raiz / cfg.pasta_testes / pbi


def _rel(cfg: Config, p: Path) -> str:
    try:
        return str(p.relative_to(cfg.raiz)).replace(os.sep, "/")
    except ValueError:
        return str(p)
