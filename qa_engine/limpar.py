"""qa limpar: apaga do PC só o que já está anexado na Task (nome e tamanho conferidos), com plano e hash.
Nunca apaga nada no Azure DevOps (o cliente da API nem tem exclusão)."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

from .ado import AdoCliente, ErroTrava, tamanhos_anexos
from .config import Config, ErroConfig

PROTEGIDAS = {".auth", ".env", ".git", ".qa", "node_modules", "casos", "config", "login", "fluxos", "testes",
              "scripts", "skills", "docs", ".venv", "evidencias-manuais"}
RE_EXECUCAO = re.compile(r"^\d{8}-\d{6}$")


def _dentro(base: Path, alvo: Path) -> bool:
    try:
        alvo.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def _base(cfg: Config, pbi: str, pasta: str | None) -> Path:
    base = (cfg.raiz / pasta) if pasta else cfg.dir_pbi(pbi)
    if not _dentro(cfg.raiz, base):
        raise ErroTrava("--pasta precisa estar dentro do projeto")
    rel = base.resolve().relative_to(cfg.raiz.resolve())
    if not rel.parts or rel.parts[0] in PROTEGIDAS or any(p in PROTEGIDAS for p in rel.parts):
        raise ErroTrava(f"{rel.as_posix() or '.'} é pasta protegida: só saídas e evidências podem ser limpas")
    if not base.exists():
        raise ErroConfig(f"pasta não existe: {rel.as_posix()}")
    return base


def _protegido(rel: Path) -> bool:
    return any(p in PROTEGIDAS for p in rel.parts) or rel.suffix in {".ts", ".py", ".yaml", ".yml", ".env"}


def montar(cfg: Config, pbi: str, task: int, cli: AdoCliente, pasta: str | None = None) -> dict:
    base = _base(cfg, pbi, pasta)
    anexos = {n: t for n, t in tamanhos_anexos(cli.work_item(task)).items() if n}
    arquivos, pastas = [], []
    # pastas de execução do qa cujas evidências (carimbo no nome) já estão na Task; a última fica
    execucoes = sorted(p for p in base.iterdir() if p.is_dir() and RE_EXECUCAO.match(p.name))
    ponteiro = cfg.dir_pbi(pbi) / "ultima.txt"
    ultima = ponteiro.read_text(encoding="utf-8").strip() if ponteiro.exists() else ""
    for p in execucoes:
        carimbo = p.name[:13]
        if p.name != ultima and any(f"_{carimbo}" in n for n in anexos):
            tam = sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
            pastas.append({"caminho": p.relative_to(cfg.raiz).as_posix(), "bytes": tam})
    cobertas = {Path(x["caminho"]) for x in pastas}
    for f in sorted(base.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(cfg.raiz)
        if _protegido(rel) or any(_dentro(cfg.raiz / c, f) for c in cobertas):
            continue
        tam = f.stat().st_size
        if anexos.get(f.name) == tam:
            arquivos.append({"caminho": rel.as_posix(), "bytes": tam})
    conteudo = {"pbi": pbi, "task": int(task), "arquivos": arquivos, "pastas": pastas}
    conteudo["hash"] = hashlib.sha256(json.dumps(conteudo, sort_keys=True).encode()).hexdigest()[:12]
    return conteudo


def gravar(cfg: Config, plano: dict, pasta: str | None) -> Path:
    arq = cfg.dir_pbi(plano["pbi"]) / "limpeza.json"
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps({**plano, "pasta": pasta}, ensure_ascii=False, indent=2), encoding="utf-8")
    return arq


def aplicar(cfg: Config, pbi: str, hash_aprovado: str, cli_fabrica) -> tuple[int, int]:
    arq = cfg.dir_pbi(pbi) / "limpeza.json"
    if not arq.exists():
        raise ErroConfig(f"sem plano de limpeza: rode qa limpar {pbi} --task <id>")
    gravado = json.loads(arq.read_text(encoding="utf-8"))
    if gravado.get("hash") != hash_aprovado:
        raise ErroTrava(f"hash aprovado ({hash_aprovado}) não é o do plano gravado ({gravado.get('hash')})")
    novo = montar(cfg, pbi, gravado["task"], cli_fabrica(gravado["task"]), gravado.get("pasta"))
    if novo["hash"] != hash_aprovado:
        raise ErroTrava("o plano mudou (arquivo novo, anexo removido da Task ou pasta alterada). Rode qa limpar de novo.")
    n, total = 0, 0
    for item in novo["arquivos"]:
        alvo = cfg.raiz / item["caminho"]
        if not _dentro(cfg.dir_saida if not gravado.get("pasta") else cfg.raiz / gravado["pasta"], alvo):
            raise ErroTrava(f"{item['caminho']} fora da pasta do plano")
        alvo.unlink()
        n, total = n + 1, total + item["bytes"]
    for item in novo["pastas"]:
        alvo = cfg.raiz / item["caminho"]
        qtd = sum(1 for f in alvo.rglob("*") if f.is_file())
        shutil.rmtree(alvo)
        n, total = n + qtd, total + item["bytes"]
    arq.rename(arq.with_name("limpeza-aplicada.json"))
    return n, total
