"""v0.4: qa registrar (Test Plans com hash e leitura de volta) e passo de massa."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "demo"))
import fake_ado  # noqa: E402

from qa_engine import cli, executar as ex, registrar as rg  # noqa: E402
from qa_engine.ado import ErroTrava  # noqa: E402
from qa_engine.config import carregar  # noqa: E402

PORTA = 8797


@pytest.fixture(scope="module")
def ado():
    srv = fake_ado.iniciar(PORTA)
    yield fake_ado.ESTADO
    srv.shutdown()


def _teste(perfil, status, png=None, erro=None):
    res = {"status": "passed" if status == "expected" else "failed", "duration": 10, "startTime": "2026-12-03T10:00:00Z",
           "attachments": [{"name": "screenshot", "contentType": "image/png", "path": png}] if png else []}
    if erro:
        res["error"] = {"message": erro}
    return {"projectName": perfil, "status": status, "results": [res]}


@pytest.fixture
def projeto(tmp_path, monkeypatch):
    (tmp_path / "qa.config.yaml").write_text(f"""base_url: http://x
perfis: [aluno, docente]
ado:
  url_base: http://127.0.0.1:{PORTA}
  organizacao: org
  projeto: proj
  pat_env: PAT_T
  test_plans:
    plano_id: 900
    configuracao: Web
""", encoding="utf-8")
    (tmp_path / ".env").write_text("PAT_T=tok\n", encoding="utf-8")
    (tmp_path / "testes/P1").mkdir(parents=True)
    (tmp_path / "testes/P1/casos-ado.yaml").write_text("CT-01: 5001\nCT-02: 5002\nCT-03: 5003\n", encoding="utf-8")
    pasta = tmp_path / "saida/P1/20261203-100000"
    pasta.mkdir(parents=True)
    (tmp_path / "saida/P1/ultima.txt").write_text(pasta.name, encoding="utf-8")
    png = pasta / "a.png"
    png.write_bytes(b"png")
    (tmp_path / "saida/P1/evidencias").mkdir()
    (tmp_path / "saida/P1/evidencias/P1_resumo.pdf").write_bytes(b"pdf")
    rel = {"stats": {"duration": 1}, "suites": [{"title": "x.spec.ts", "specs": [
        {"title": "CT-01 lista", "tests": [_teste("aluno", "expected", str(png)), _teste("docente", "expected", str(png))]},
        {"title": "CT-02 filtro", "tests": [_teste("aluno", "expected"), _teste("docente", "unexpected", erro="Error: expect(x)")]},
        {"title": "CT-04 sem mapa", "tests": [_teste("aluno", "expected")]},
        {"title": "sem id no título", "tests": [_teste("aluno", "expected")]},
    ]}]}
    (pasta / "relatorio.json").write_text(json.dumps(rel), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_plano_do_registro(projeto, ado):
    fake_ado.resetar()
    cfg = carregar()
    plano = rg.montar(cfg, "P1", rg.cliente(cfg))
    itens = {i["caso"]: i for i in plano["itens"]}
    assert itens["CT-01"]["resultado"] == "Passed" and itens["CT-01"]["ponto"] == 7001
    assert itens["CT-02"]["resultado"] == "Failed" and "docente failed" not in itens["CT-02"]["comentario"]
    assert "docente falhou" in itens["CT-02"]["comentario"]
    assert plano["fora"]["sem_mapa"] == ["CT-04"] and plano["fora"]["sem_id_no_titulo"] == ["sem id no título"]
    assert "CT-03" not in itens  # caso mapeado mas sem teste nesta execução
    assert rg.montar(cfg, "P1", rg.cliente(cfg))["hash"] == plano["hash"]


def test_ponto_de_outro_plano_e_ignorado(projeto, ado):
    fake_ado.resetar()
    cfg = carregar()
    pontos = rg.cliente(cfg).pontos([5003])
    assert [p["ponto"] for p in pontos] == [7003]


def test_aplicar_registro_com_travas_e_leitura(projeto, ado):
    fake_ado.resetar()
    cfg = carregar()
    plano = rg.montar(cfg, "P1", rg.cliente(cfg))
    rg.gravar(cfg, plano)
    with pytest.raises(ErroTrava, match="não é o do plano"):
        rg.aplicar(cfg, "P1", "000000000000", rg.cliente(cfg))
    pdf = projeto / "saida/P1/evidencias/P1_resumo.pdf"
    pdf.write_bytes(b"outro")
    with pytest.raises(ErroTrava, match="mudou"):
        rg.aplicar(cfg, "P1", plano["hash"], rg.cliente(cfg))
    pdf.write_bytes(b"pdf")
    linhas = rg.aplicar(cfg, "P1", plano["hash"], rg.cliente(cfg))
    assert linhas[0].startswith("Test Run 300: 2 resultado(s)")
    assert "  OK CT-01 Passed (2 anexo(s))" in linhas and "  OK CT-02 Failed (1 anexo(s))" in linhas
    run = fake_ado.ESTADO["runs"][300]
    assert run["plan"] == "900" and run["state"] == "Completed"
    with pytest.raises(ErroTrava, match="já foi aplicado"):
        rg.aplicar(cfg, "P1", plano["hash"], rg.cliente(cfg))
    assert not [m for m in fake_ado.ESTADO["metodos"] if m[0] == "DELETE"]


def test_cli_registrar(projeto, ado, capsys):
    fake_ado.resetar()
    assert cli.main(["registrar", "P1"]) == 0
    out = capsys.readouterr().out
    assert "Passed  CT-01" in out and "hash:" in out and len(out.splitlines()) <= 15


def test_massa_antes_da_execucao(tmp_path, monkeypatch):
    script = tmp_path / "massa.py"
    script.write_text("import os, json\njson.dump({'pbi': os.environ['QA_PBI'], 'perfis': os.environ['QA_PERFIS']},"
                      " open(os.environ['QA_MASSA_SAIDA'], 'w'))\n", encoding="utf-8")
    ruim = tmp_path / "ruim.py"
    ruim.write_text("pass\n", encoding="utf-8")
    (tmp_path / "qa.config.yaml").write_text(f"""base_url: http://x
perfis: [a, b]
massa:
  comando: '"{sys.executable}" massa.py'
""".replace("\\\\", "/"), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    cfg = carregar(tmp_path)
    pasta = tmp_path / "saida/P1/exec"
    pasta.mkdir(parents=True)
    cod, arq = ex.gerar_massa(cfg, "P1", cfg.perfis, pasta)
    assert cod == 0 and json.loads(arq.read_text()) == {"pbi": "P1", "perfis": "a,b"}
    cfg.massa["comando"] = f'"{sys.executable}" ruim.py'.replace("\\", "/")
    cod, _ = ex.gerar_massa(cfg, "P1", cfg.perfis, pasta)
    assert cod == 1  # terminou sem gravar a massa
