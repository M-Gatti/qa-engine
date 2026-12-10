"""qa setup: confere o ambiente, instala o Playwright do projeto e copia os modelos sem sobrescrever."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__
from .config import ARQUIVO_CONFIG, ErroConfig, carregar, variaveis_exigidas

MODELOS = Path(__file__).parent / "modelos"

# (origem em modelos/, destino no projeto, sobrescreve?)
# .qa/ é do motor: sempre atualizado. O resto é do projeto: só cria se não existir.
COPIAS = [
    ("motor/sessao.ts", ".qa/motor/sessao.ts", True),
    ("motor/fixtures.ts", ".qa/motor/fixtures.ts", True),
    ("motor/interacao.ts", ".qa/motor/interacao.ts", True),
    ("motor/login-microsoft.ts", ".qa/motor/login-microsoft.ts", True),
    ("motor/explorar/explorar.config.ts", ".qa/motor/explorar/explorar.config.ts", True),
    ("motor/explorar/explorar.spec.ts", ".qa/motor/explorar/explorar.spec.ts", True),
    ("motor/explorar/higiene.ts", ".qa/motor/explorar/higiene.ts", True),
    ("prompts/README.md", ".qa/prompts/README.md", True),
    ("prompts/1-ler-pbi.md", ".qa/prompts/1-ler-pbi.md", True),
    ("prompts/2-casos.md", ".qa/prompts/2-casos.md", True),
    ("prompts/3-testes.md", ".qa/prompts/3-testes.md", True),
    ("prompts/4-corrigir-falha.md", ".qa/prompts/4-corrigir-falha.md", True),
    ("prompts/5-aprovar-plano.md", ".qa/prompts/5-aprovar-plano.md", True),
    ("prompts/0-adaptar.md", ".qa/prompts/0-adaptar.md", True),
    ("prompts/6-mapa-para-testes.md", ".qa/prompts/6-mapa-para-testes.md", True),
    ("playwright.config.ts", "qa.playwright.config.ts", False),
    ("login/login.setup.ts", "login/login.setup.ts", False),
    ("qa.config.exemplo.yaml", ARQUIVO_CONFIG, False),
    ("env.exemplo", ".env.exemplo", True),
    ("vscode/tasks.json", ".vscode/tasks.json", False),
    ("cursor/qa.mdc", ".cursor/rules/qa.mdc", False),
    ("cursor/qa-motor.mdc", ".cursor/rules/qa-motor.mdc", True),   # regras do motor: sempre atualizadas
    ("cursor/qa-motor.mdc", ".qa/REGRAS.md", True),                # a mesma regra, para quem usa AGENTS.md
    ("botoes/qa-setup.bat", "botoes/qa-setup.bat", False),
    ("botoes/qa-login.bat", "botoes/qa-login.bat", False),
    ("botoes/qa-executar.bat", "botoes/qa-executar.bat", False),
    ("botoes/qa-evidencias.bat", "botoes/qa-evidencias.bat", False),
    ("botoes/qa-plano.bat", "botoes/qa-plano.bat", False),
    ("botoes/qa-aplicar.bat", "botoes/qa-aplicar.bat", False),
    ("botoes/qa-status.bat", "botoes/qa-status.bat", False),
    ("botoes/qa-explorar.bat", "botoes/qa-explorar.bat", False),
]

IGNORAR = [".auth/", ".env", "node_modules/", "saida/", "evidencias-manuais/", "test-results/",
           "playwright-report/", "*.webm", "*.mp4", "*.pdf",
           "mapa/**/*.png", "mapa/**/mapa.json", "mapa/**/explorar.log", "mapa/**/relatorio.json", "mapa/**/test-results/"]


def _cmd(*args: str, cwd: Path | None = None) -> tuple[int, str]:
    exe = shutil.which(args[0]) or shutil.which(args[0] + ".cmd") or args[0]
    try:
        r = subprocess.run([exe, *args[1:]], cwd=cwd, capture_output=True, text=True, timeout=900)
        return r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


EDITOR = {"vscode/tasks.json", "cursor/qa.mdc", "cursor/qa-motor.mdc"}  # vão para a pasta aberta no Cursor


def _config_bruta(raiz: Path) -> dict:
    import yaml
    arq = raiz / ARQUIVO_CONFIG
    try:
        return (yaml.safe_load(arq.read_text(encoding="utf-8")) or {}) if arq.exists() else {}
    except yaml.YAMLError:
        return {}


def copiar_modelos(raiz: Path) -> list[str]:
    linhas = []
    criados, atualizados, mantidos = [], [], []
    bruto = _config_bruta(raiz)
    editor = (raiz / str(bruto.get("pasta_editor", "."))).resolve()
    rel = os.path.relpath(raiz.resolve(), editor).replace(os.sep, "/")
    for origem, destino, sobrescreve in COPIAS:
        if origem == "login/login.setup.ts" and (bruto.get("login") or {}).get("comando"):
            continue  # o projeto tem login próprio
        if origem == "cursor/qa.mdc" and bruto.get("regra_cursor") is False:
            continue  # o projeto tem as próprias regras: não cria a qa.mdc genérica
        if origem == "cursor/qa-motor.mdc" and destino.startswith(".cursor/") and bruto.get("regra_motor") is False:
            continue  # o projeto não quer a regra do motor no Cursor (fica só o .qa/REGRAS.md)
        base = editor if origem in EDITOR and not destino.startswith(".qa/") else raiz
        dst = base / destino
        if dst.exists() and not sobrescreve:
            mantidos.append(destino)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        existia = dst.exists()
        if origem == "vscode/tasks.json" and rel != ".":
            texto = (MODELOS / origem).read_text(encoding="utf-8")
            texto = texto.replace("${workspaceFolder}/.venv", "${workspaceFolder}/" + rel + "/.venv")
            texto = texto.replace("${workspaceFolder}\\\\.venv", "${workspaceFolder}\\\\" + rel.replace("/", "\\\\") + "\\\\.venv")
            texto = texto.replace('"cwd": "${workspaceFolder}"', '"cwd": "${workspaceFolder}/' + rel + '"')
            dst.write_text(texto, encoding="utf-8")
        else:
            shutil.copyfile(MODELOS / origem, dst)
        (atualizados if existia else criados).append(destino)
    (raiz / ".qa" / "VERSAO").write_text(__version__ + "\n", encoding="utf-8")
    ci = editor / ".cursorignore"
    atuais = ci.read_text(encoding="utf-8").splitlines() if ci.exists() else []
    novos = [x for x in IGNORAR if x not in atuais]
    if novos:
        ci.write_text("\n".join([*atuais, *novos]) + "\n", encoding="utf-8")
    if criados:
        do_projeto = [c for c in criados if not c.startswith(".qa/")]
        linhas.append(f"  + criados: {len(criados)} arquivo(s); do projeto: {', '.join(do_projeto) or 'nenhum'}")
    if atualizados:
        linhas.append(f"  ~ motor atualizado em .qa/ (v{__version__})")
    if mantidos:
        linhas.append(f"  = mantidos (já existiam): {len(mantidos)}")
    if novos:
        linhas.append(f"  + .cursorignore: {len(novos)} linha(s)")
    return linhas


def rodar(raiz: Path, instalar: bool = True) -> int:
    print(f"qa setup (qa-engine {__version__}) em {raiz}")
    problemas = 0

    ok_py = sys.version_info >= (3, 10)
    print(f"  {'OK' if ok_py else 'FALTA'} Python {sys.version.split()[0]}{'' if ok_py else ' (precisa 3.10+)'}")
    problemas += not ok_py

    cod, saida = _cmd("node", "--version")
    print(f"  {'OK' if cod == 0 else 'FALTA'} Node {saida if cod == 0 else '(instale o Node 18+)'}")
    problemas += cod != 0

    try:
        from .evidencias import ffmpeg_exe
        ffmpeg_exe()
        print("  OK ffmpeg (imageio-ffmpeg)")
    except RuntimeError:
        print("  FALTA ffmpeg: pip install imageio-ffmpeg")
        problemas += 1

    for linha in copiar_modelos(raiz):
        print(linha)

    if cod == 0:
        tem_pw = (raiz / "node_modules" / "@playwright" / "test").exists()
        if not tem_pw and instalar:
            if not (raiz / "package.json").exists():
                _cmd("npm", "init", "-y", cwd=raiz)
            c2, s2 = _cmd("npm", "install", "-D", "@playwright/test", cwd=raiz)
            tem_pw = c2 == 0
            if c2 != 0:
                print(f"  FALTA @playwright/test: npm install falhou ({s2.splitlines()[-1] if s2 else ''})")
        if tem_pw:
            from .executar import comando_playwright
            pw = comando_playwright(raiz)
            c3, s3 = _cmd(*pw, "--version", cwd=raiz)
            import re
            versao = re.search(r"Version ([\d.]+)", s3 or "")
            print(f"  {'OK' if c3 == 0 else 'FALTA'} Playwright {versao.group(1) if versao else ''}")
            if instalar and os.environ.get("PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD") == "1":
                print("  AVISO navegadores não instalados (PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1)")
            elif instalar:
                _cmd(*pw, "install", "ffmpeg", cwd=raiz)  # gravação de vídeo
                c4, _ = _cmd(*pw, "install", "chromium", cwd=raiz)
                _cmd(*pw, "install", "chromium-headless-shell", cwd=raiz)  # as duas opções do --navegador
                print(f"  {'OK' if c4 == 0 else 'AVISO'} navegador chromium"
                      f"{'' if c4 == 0 else ' não instalado (use navegador.canal: chrome ou msedge no qa.config.yaml)'}")
        else:
            print("  FALTA @playwright/test no projeto (rode qa setup sem --checar)")
            problemas += 1

    try:
        cfg = carregar(raiz)
        print(f"  OK {ARQUIVO_CONFIG}: projeto {cfg.projeto}, perfis {', '.join(p.nome for p in cfg.perfis)}")
        amb = cfg.ambiente()
        faltam = [n for n in variaveis_exigidas(cfg) if not amb.get(n)]
        if faltam:
            print(f"  FALTA no .env: {', '.join(faltam)}")
            problemas += 1
        else:
            print("  OK .env: todas as variáveis definidas")
    except ErroConfig as e:
        print(f"  FALTA {ARQUIVO_CONFIG}: {e}")
        problemas += 1

    print("Pronto." if not problemas else f"{problemas} pendência(s) acima.")
    return 0 if not problemas else 1
