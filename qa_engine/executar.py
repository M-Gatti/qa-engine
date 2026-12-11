"""Roda o Playwright (login e testes) com saída em arquivo e resumo curto.
Testes: um processo por perfil (cada perfil pode ter variáveis próprias e filtro de casos)."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

import yaml

from .config import Config, ErroConfig, Perfil

PONTEIRO_ULTIMA = "ultima.txt"
ARQUIVO_FILTRO = "perfis.yaml"


def _npx() -> str:
    return shutil.which("npx") or shutil.which("npx.cmd") or "npx"


# No Windows, .cmd e .bat passam pelo cmd.exe, que interpreta estes caracteres nos argumentos.
_CMD_ESPECIAIS = set('|&<>^"%')


def comando_playwright(raiz: Path) -> list[str]:
    """Playwright chamado pelo Node, sem npx nem shell.
    O npx.cmd do Windows passa pelo cmd.exe, que corta argumentos como --grep-invert "A|B"."""
    for partes in (("@playwright", "test", "cli.js"), ("playwright", "cli.js")):
        cli = raiz.joinpath("node_modules", *partes)
        if cli.exists():
            return [shutil.which("node") or "node", str(cli)]
    return [_npx(), "playwright"]


def conferir_argumentos(cmd: list[str]) -> None:
    """Recusa argumento que o cmd.exe interpretaria quando o comando é um .cmd/.bat."""
    exe = (shutil.which(cmd[0]) or cmd[0]).lower()
    if not exe.endswith((".cmd", ".bat")):
        return
    ruins = [a for a in cmd[1:] if _CMD_ESPECIAIS & set(a)]
    if ruins:
        raise ErroConfig(
            f"o Playwright do projeto não foi encontrado e o {Path(exe).name} cortaria o argumento "
            f"'{ruins[0]}' no Windows. Rode 'qa setup' para instalar o @playwright/test no projeto.")


def _qa_run(cfg: Config, modo: str, perfis: list[Perfil], saida: Path, pbi: str | None = None) -> str:
    return json.dumps(
        {
            "modo": modo,
            "pbi": pbi,
            "perfis": [{"nome": p.nome, "sessao": p.sessao, "usuario_env": p.usuario_env, "senha_env": p.senha_env}
                       for p in perfis],
            "saida": str(saida),
            "base_url": cfg.base_url,
            # testes e login usam o config do projeto: "auto" e "headless" viram o padrão do Playwright;
            # o explorador recebe o valor como está e decide no explorar.config.ts
            "canal": cfg.canal if modo == "explorar" else ("" if cfg.canal in ("auto", "headless") else cfg.canal),
            "pasta_testes": cfg.pasta_testes,
            "auth_dir": str(cfg.dir_auth),
            "tentativas": cfg.tentativas,
            "evidencias": {"ritmo_ms": cfg.evidencia_ritmo_ms, "pausa_final_ms": cfg.evidencia_pausa_final_ms,
                           "legenda": cfg.evidencia_legenda},
        }
    )


TEMPO_LIMITE = 124  # código de saída quando o processo passa do tempo


# Linhas de andamento do Playwright (reporter list/line): "[3/11] [perfil] › ...", "✓ 3 [perfil] ...", "✘ ..."
_PROGRESSO = re.compile(r"^\s*(\[\d+/\d+\]|[✓✔✘✗×]\s|ok \d+ |x \d+ |explorar › )")


def _ecoar(linha: str, prefixo: str = "") -> None:
    """Mostra uma linha curta no terminal sem quebrar em console que não aceita UTF-8."""
    import sys
    texto = "  " + prefixo + re.sub(r"\x1b\[[0-9;]*m", "", linha.strip())[:140]
    enc = getattr(sys.stdout, "encoding", None) or "utf-8"
    print(texto.encode(enc, "replace").decode(enc), flush=True)


def _executar(cmd: list[str], cwd: Path, amb: dict, log: Path, limite_s: float | None = None,
              eco: bool = False, prefixo: str = "") -> int:
    """Roda o comando com a saída inteira no log. Com eco, mostra no terminal só as linhas de andamento."""
    conferir_argumentos(cmd)
    import threading
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"\n$ {' '.join(cmd)}  [{datetime.now():%Y-%m-%d %H:%M:%S}]\n")
        f.flush()
        exe = shutil.which(cmd[0]) or cmd[0]
        proc = subprocess.Popen([exe, *cmd[1:]], cwd=cwd, env=amb, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        estourou = threading.Event()

        def encerrar() -> None:
            estourou.set()
            proc.kill()

        relogio = threading.Timer(limite_s, encerrar) if limite_s else None
        if relogio:
            relogio.daemon = True
            relogio.start()
        try:
            for linha in proc.stdout:
                f.write(linha)
                if eco and _PROGRESSO.match(linha):
                    f.flush()
                    _ecoar(linha, prefixo)
            proc.wait()
        finally:
            if relogio:
                relogio.cancel()
        if estourou.is_set():
            f.write(f"\n[qa] passou de {limite_s:.0f}s: processo encerrado\n")
            return TEMPO_LIMITE
    return proc.returncode


def rodar_playwright(cfg: Config, modo: str, perfis: list[Perfil], saida: Path, log: Path,
                     pbi: str | None = None, headed: bool = False, extra: list[str] | None = None,
                     env_extra: dict | None = None, config: Path | None = None,
                     limite_s: float | None = None) -> int:
    saida.mkdir(parents=True, exist_ok=True)
    amb = cfg.ambiente()
    amb.update(env_extra or {})
    amb["QA_RUN"] = _qa_run(cfg, modo, perfis, saida, pbi)
    amb.setdefault("FORCE_COLOR", "0")
    cmd = [*comando_playwright(cfg.raiz), "test", "-c", str(config or cfg.raiz / cfg.playwright_config)]
    if headed:
        cmd.append("--headed")
    cmd += extra or []
    limite = limite_s or (float(cfg.login.get("limite_s", 300)) if modo == "login" else float(cfg.limite_execucao_s))
    return _executar(cmd, cfg.raiz, amb, log, limite, eco=modo != "login")


# ---------- sessões ----------

def arquivo_sessao(cfg: Config, sessao: str) -> Path:
    return cfg.dir_auth / f"{sessao}.json"


def idade_sessao_h(cfg: Config, sessao: str) -> float | None:
    arq = arquivo_sessao(cfg, sessao)
    if not arq.exists():
        return None
    return (time.time() - arq.stat().st_mtime) / 3600


def normalizar_expira(valor) -> float | None:
    """Validade em epoch ms. Aceita ms, segundos (exp de JWT/MSAL) e data ISO; o resto é ignorado."""
    if valor in (None, "", 0):
        return None
    if isinstance(valor, str):
        return _de_texto(valor)
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return None
    return v * 1000 if v < 1e11 else v  # abaixo de 1e11 é segundo (1e11 ms = 1973)


def _de_texto(valor: str) -> float | None:
    t = valor.strip()
    try:
        return normalizar_expira(float(t))
    except ValueError:
        pass
    try:
        return datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp() * 1000
    except ValueError:
        return None


def _expira_em(cfg: Config, sessao: str) -> float | None:
    """Validade gravada pelo login (salvarSessao com expiraEm), em epoch ms."""
    try:
        valor = json.loads(arquivo_sessao(cfg, sessao).read_text(encoding="utf-8")).get("qa_expira_em")
    except (OSError, ValueError, AttributeError):
        return None
    return normalizar_expira(valor)


def sessao_valida(cfg: Config, sessao: str) -> bool:
    idade = idade_sessao_h(cfg, sessao)
    if idade is None:
        return False
    exp = _expira_em(cfg, sessao)
    if exp is not None:
        return exp > (time.time() + 60) * 1000
    return idade < cfg.sessao_validade_horas


def sessoes(perfis: list[Perfil]) -> list[Perfil]:
    """Um perfil representante por arquivo de sessão (perfis que dividem conta fazem 1 login)."""
    vistos: dict[str, Perfil] = {}
    for p in perfis:
        vistos.setdefault(p.sessao, p)
    return list(vistos.values())


def _login_comando(cfg: Config, rep: Perfil, forcar: bool, log: Path) -> int:
    lg = cfg.login
    amb = cfg.ambiente()
    for k, v in (lg.get("env") or {}).items():
        amb[str(k)] = str(v).format(sessao=rep.sessao, perfil=rep.nome)
    if forcar:
        amb.update({str(k): str(v) for k, v in (lg.get("renovar_env") or {}).items()})
    amb.setdefault("FORCE_COLOR", "0")
    cmd = shlex.split(lg["comando"], posix=True)
    return _executar(cmd, cfg.raiz, amb, log, float(lg.get("limite_s", 300)))


def precisa_login(cfg: Config, p: Perfil) -> bool:
    return bool(cfg.login.get("comando") or p.usuario_env)


def login(cfg: Config, perfis: list[Perfil], forcar: bool = False, headed: bool = False) -> tuple[int, list[str]]:
    linhas: list[str] = []
    reps = [p for p in sessoes(perfis) if precisa_login(cfg, p)]
    if not reps:
        return 0, ["  sem login: perfis sem credenciais"]
    pendentes = [p for p in reps if forcar or not sessao_valida(cfg, p.sessao)]
    for p in reps:
        if p not in pendentes:
            linhas.append(f"  OK {p.sessao:<14} sessão válida ({idade_sessao_h(cfg, p.sessao):.1f}h)")
    if not pendentes:
        return 0, linhas
    saida = cfg.dir_saida / "_login"
    log = saida / "login.log"
    saida.mkdir(parents=True, exist_ok=True)
    antes = {p.sessao: arquivo_sessao(cfg, p.sessao).stat().st_mtime if arquivo_sessao(cfg, p.sessao).exists() else 0
             for p in pendentes}
    codigos: dict[str, int] = {}
    if cfg.login.get("comando"):
        for p in pendentes:
            codigos[p.sessao] = _login_comando(cfg, p, forcar, log)
    else:
        cod = rodar_playwright(cfg, "login", pendentes, saida, log, headed=headed)
        codigos = {p.sessao: cod for p in pendentes}
    falhou = False
    for p in pendentes:
        arq = arquivo_sessao(cfg, p.sessao)
        novo = arq.exists() and arq.stat().st_mtime > antes[p.sessao]
        if novo:
            txt, ok = "login feito", True
        elif arq.exists() and codigos[p.sessao] == 0 and not forcar:
            txt, ok = "sessão conferida pelo login do projeto", True  # o projeto decidiu que ainda vale
        elif codigos[p.sessao] == TEMPO_LIMITE:
            txt, ok = "login passou do tempo limite", False
        else:
            txt, ok = "login falhou", False
        linhas.append(f"  {'OK' if ok else 'x '} {p.sessao:<14} {txt}")
        falhou |= not ok
    if falhou:
        linhas.append(f"  log: {_rel(cfg, log)}")
        if not headed:
            linhas.append("  dica: login com MFA, tour ou tela que só passa com o navegador aberto: rode de novo com --headed")
    return (1 if falhou else 0), linhas


# ---------- massa ----------

def gerar_massa(cfg: Config, pbi: str, perfis: list[Perfil], pasta: Path) -> tuple[int, Path]:
    """Roda o comando de massa do projeto. Ele recebe QA_PBI, QA_PERFIS e QA_MASSA_SAIDA (json a gravar)."""
    if not cfg.massa.get("comando"):
        raise ErroConfig("defina massa.comando no qa.config.yaml para usar --com-massa")
    saida = cfg.dir_pbi(pbi) / "massa.json"
    amb = cfg.ambiente()
    amb.update({str(k): str(v).format(pbi=pbi) for k, v in (cfg.massa.get("env") or {}).items()})
    amb.update({"QA_PBI": pbi, "QA_PERFIS": ",".join(p.nome for p in perfis), "QA_MASSA_SAIDA": str(saida),
                "FORCE_COLOR": "0"})
    antes = saida.stat().st_mtime if saida.exists() else 0
    cod = _executar(shlex.split(cfg.massa["comando"], posix=True), cfg.raiz, amb, pasta / "massa.log",
                    float(cfg.massa.get("limite_s", 900)))
    if cod == 0 and (not saida.exists() or saida.stat().st_mtime <= antes):
        cod = 1  # o comando terminou mas não gravou a massa
    return cod, saida


# ---------- filtros por PBI ----------

def filtro_pbi(cfg: Config, pbi: str) -> dict:
    arq = pasta_testes_pbi(cfg, pbi) / ARQUIVO_FILTRO
    if not arq.exists():
        return {}
    dados = yaml.safe_load(arq.read_text(encoding="utf-8")) or {}
    if not isinstance(dados, dict):
        raise ErroConfig(f"{_rel(cfg, arq)} precisa ser um mapa (perfis, ignorar, <perfil>: {{so|exceto}})")
    return dados


def _alternativa(ids: list[str]) -> str:
    return "|".join(rf"\b{re.escape(str(i))}\b" for i in ids)


def args_filtro(filtro: dict, perfil: str) -> list[str]:
    regra = filtro.get(perfil) or {}
    so = list(regra.get("so") or [])
    fora = list(filtro.get("ignorar") or []) + list(regra.get("exceto") or [])
    args: list[str] = []
    if so:
        args += ["--grep", _alternativa(so)]
    if fora:
        args += ["--grep-invert", _alternativa(fora)]
    return args


def perfis_da_pbi(cfg: Config, pbi: str, pedido: str | None) -> list[Perfil]:
    if pedido:
        return cfg.escolher_perfis(pedido)
    nomes = filtro_pbi(cfg, pbi).get("perfis")
    return cfg.escolher_perfis(",".join(nomes)) if nomes else list(cfg.perfis)


# ---------- execuções ----------

def nova_pasta_execucao(cfg: Config, pbi: str) -> Path:
    pasta = cfg.dir_pbi(pbi) / datetime.now().strftime("%Y%m%d-%H%M%S")
    pasta.mkdir(parents=True, exist_ok=True)
    (cfg.dir_pbi(pbi) / PONTEIRO_ULTIMA).write_text(pasta.name, encoding="utf-8")
    return pasta


def executar_testes(cfg: Config, pbi: str, perfis: list[Perfil], pasta: Path, headed: bool = False,
                    grep: str | None = None) -> tuple[int, list[str]]:
    """Um processo do Playwright por perfil; junta os relatórios em pasta/relatorio.json."""
    log = pasta / "execucao.log"
    filtro = filtro_pbi(cfg, pbi)
    suites, duracao, sem_relatorio = [], 0, []
    pior = 0
    for p in perfis:
        sub = pasta / p.nome
        extra = args_filtro(filtro, p.nome)
        if grep:
            extra += ["--grep", grep]
        cod = rodar_playwright(cfg, "testes", [p], sub, log, pbi=pbi, headed=headed, extra=extra, env_extra=p.env)
        pior = max(pior, cod)
        rel = sub / "relatorio.json"
        if not rel.exists():
            sem_relatorio.append(p.nome)
            continue
        dados = json.loads(rel.read_text(encoding="utf-8"))
        suites += dados.get("suites", [])
        duracao += int((dados.get("stats") or {}).get("duration", 0))
    (pasta / "relatorio.json").write_text(json.dumps({"suites": suites, "stats": {"duration": duracao}}),
                                          encoding="utf-8")
    return pior, sem_relatorio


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
