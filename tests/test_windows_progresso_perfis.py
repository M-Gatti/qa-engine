"""0.5.0: Playwright pelo Node (sem cmd.exe), progresso no terminal e qa perfis sem valores."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from qa_engine import cli, executar as ex
from qa_engine.config import ErroConfig


def test_playwright_pelo_node_quando_instalado(tmp_path):
    cli_js = tmp_path / "node_modules" / "@playwright" / "test" / "cli.js"
    cli_js.parent.mkdir(parents=True)
    cli_js.write_text("")
    cmd = ex.comando_playwright(tmp_path)
    assert cmd[1] == str(cli_js)
    assert Path(cmd[0]).name.lower().startswith("node")


def test_grep_invert_com_tres_ids_chega_inteiro(tmp_path):
    """O argumento com | chega como UM argumento ao processo (sem shell no meio)."""
    filtro = {"ignorar": ["AT-010", "AT-009", "AT-011"]}
    extra = ex.args_filtro(filtro, "estudante")
    assert extra[0] == "--grep-invert"
    eco = tmp_path / "eco.py"
    eco.write_text("import sys, json; print(json.dumps(sys.argv[1:]))")
    log = tmp_path / "log.txt"
    cod = ex._executar([sys.executable, str(eco), *extra], tmp_path, dict(os.environ), log)
    assert cod == 0
    assert '"' + extra[1].replace("\\", "\\\\") + '"' in log.read_text(encoding="utf-8")
    assert extra[1].count("|") == 2


def test_cmd_do_windows_com_pipe_para_com_aviso(tmp_path, monkeypatch):
    monkeypatch.setattr(ex.shutil, "which", lambda n: r"C:\node\npx.cmd")
    with pytest.raises(ErroConfig, match="qa setup"):
        ex.conferir_argumentos(["npx", "playwright", "test", "--grep-invert", r"\bA\b|\bB\b"])
    ex.conferir_argumentos(["npx", "playwright", "test", "--grep", "AT-001"])  # sem caractere especial: segue


def test_progresso_aparece_no_terminal_e_log_fica_completo(tmp_path, capsys):
    fala = tmp_path / "fala.py"
    fala.write_text(
        "print('Running 2 tests using 1 worker')\n"
        "print('[1/2] [estudante] › home.spec.ts › CT-01 saudação')\n"
        "print('detalhe interno que não vai para a tela')\n"
        "print('[2/2] [estudante] › home.spec.ts › CT-02 sino')\n", encoding="utf-8")
    log = tmp_path / "execucao.log"
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    cod = ex._executar([sys.executable, str(fala)], tmp_path, env, log, eco=True)
    assert cod == 0
    tela = capsys.readouterr().out
    assert "[1/2]" in tela and "[2/2]" in tela
    assert "detalhe interno" not in tela
    assert "detalhe interno" in log.read_text(encoding="utf-8")


def test_tempo_limite_encerra(tmp_path):
    dorme = tmp_path / "dorme.py"
    dorme.write_text("import time\ntime.sleep(30)\n")
    log = tmp_path / "log.txt"
    assert ex._executar([sys.executable, str(dorme)], tmp_path, dict(os.environ), log, limite_s=1) == ex.TEMPO_LIMITE
    assert "passou de" in log.read_text(encoding="utf-8")


def test_qa_perfis_nao_mostra_valores(tmp_path, monkeypatch, capsys):
    senha = "s3nh4-" + os.urandom(4).hex()
    email = "conta-" + os.urandom(3).hex() + "@exemplo.test"
    (tmp_path / "qa.config.yaml").write_text(
        "projeto: demo\nbase_url: https://exemplo.test\nperfis:\n"
        "  - nome: estudante\n    usuario_env: QA_EST_EMAIL\n    senha_env: QA_EST_SENHA\n"
        "  - nome: docente\n    usuario_env: QA_DOC_EMAIL\n    senha_env: QA_DOC_SENHA\n"
        "    nota: docente com relatórios\n", encoding="utf-8")
    (tmp_path / ".env").write_text(f"QA_EST_EMAIL={email}\nQA_EST_SENHA={senha}\n", encoding="utf-8")
    for k in ("QA_EST_EMAIL", "QA_EST_SENHA", "QA_DOC_EMAIL", "QA_DOC_SENHA"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.chdir(tmp_path)
    cod = cli.main(["perfis"])
    tela = capsys.readouterr().out
    assert cod == 1  # docente sem variáveis
    assert senha not in tela and email not in tela
    assert "QA_EST_EMAIL (definida)" in tela
    assert "QA_DOC_EMAIL (FALTA no .env)" in tela
    assert "nota: docente com relatórios" in tela


def test_regra_do_motor_atualiza_sem_tocar_na_do_projeto(tmp_path):
    from qa_engine.setup import copiar_modelos
    (tmp_path / "qa.config.yaml").write_text("base_url: http://x\nperfis: [a]\n", encoding="utf-8")
    regras = tmp_path / ".cursor" / "rules"
    regras.mkdir(parents=True)
    (regras / "qa.mdc").write_text("padrões do projeto", encoding="utf-8")
    (regras / "qa-motor.mdc").write_text("versão velha", encoding="utf-8")
    copiar_modelos(tmp_path)
    assert (regras / "qa.mdc").read_text(encoding="utf-8") == "padrões do projeto"
    motor = (regras / "qa-motor.mdc").read_text(encoding="utf-8")
    assert "Nunca suba o app local" in motor and "qa perfis" in motor
    assert (tmp_path / ".qa" / "REGRAS.md").read_text(encoding="utf-8") == motor


def test_regra_cursor_false_tira_so_a_qa_mdc(tmp_path):
    from qa_engine.setup import copiar_modelos
    (tmp_path / "qa.config.yaml").write_text("regra_cursor: false\nbase_url: http://x\nperfis: [a]\n", encoding="utf-8")
    copiar_modelos(tmp_path)
    assert not (tmp_path / ".cursor/rules/qa.mdc").exists()
    assert (tmp_path / ".cursor/rules/qa-motor.mdc").exists()
    assert (tmp_path / ".qa" / "REGRAS.md").exists()


def test_regra_motor_false_deixa_so_o_regras_md(tmp_path):
    from qa_engine.setup import copiar_modelos
    (tmp_path / "qa.config.yaml").write_text("regra_cursor: false\nregra_motor: false\nbase_url: http://x\nperfis: [a]\n",
                                             encoding="utf-8")
    copiar_modelos(tmp_path)
    assert not (tmp_path / ".cursor").exists()
    assert (tmp_path / ".qa" / "REGRAS.md").exists()
