"""Spec 0042: casos.md no Test Plans, importação, regressão e cobertura."""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "demo"))
import fake_ado  # noqa: E402

from qa_engine import casos as cs, cli, executar as ex, registrar as rg, regressao as rgs  # noqa: E402
from qa_engine.ado import ErroApi, ErroTrava  # noqa: E402
from qa_engine.config import ErroConfig, carregar  # noqa: E402

PORTA = 8799
MD = """# Casos: PBI 200

Suíte: home

## CT-01 Lista na home
- Título: Validar itens da home.
- Cobre: CA001, RGN002.
- Tags: smoke, web
- Massa: 3 itens.
- Uma anotação que não vai para o Azure.
- Passos:
  - Dado que o aluno ({conta:aluno}) está na **Home**
  - Quando a lista tem 2 < 3 itens
  - Então deve aparecer o total

## CT-02 Sem passos ainda
- Cobre: CA002.

## CT-03 Outra suíte
- Suíte: nao-existe
- Passos:
  - Quando abrir

## Textos
- Passos:
  - isto não é caso
"""


@pytest.fixture(scope="module")
def ado():
    srv = fake_ado.iniciar(PORTA)
    yield
    srv.shutdown()


@pytest.fixture
def cfg(tmp_path, monkeypatch, ado):
    fake_ado.resetar()
    (tmp_path / "qa.config.yaml").write_text(f"""base_url: http://x
perfis:
  - {{nome: aluno, usuario_env: U_ALUNO}}
  - docente
ado:
  url_base: http://127.0.0.1:{PORTA}
  organizacao: org
  projeto: proj
  pat_env: PAT_T
  test_plans: {{plano_id: 900, configuracao: Web, configuracao_ids: [86], suites: {{home: 11, cheia: 10}}}}
""", encoding="utf-8")
    (tmp_path / ".env").write_text("PAT_T=tok\nU_ALUNO=aluno@exemplo.com\n", encoding="utf-8")
    (tmp_path / "testes/200").mkdir(parents=True)
    (tmp_path / "testes/200/casos.md").write_text(MD, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    c = carregar()
    _ultima(c, {"CT-01 a": "expected", "CT-02 b": "expected", "CT-03 c": "expected"})
    return c


def _escritas():
    return [m for m in fake_ado.ESTADO["metodos"] if m[0] != "GET"]


def test_plano_so_le_e_explica_o_que_ficou_fora(cfg):
    plano = cs.montar(cfg, "200", rg.cliente(cfg))
    assert [i["caso"] for i in plano["itens"]] == ["CT-01"]
    assert plano["fora"]["CT-02"] == "sem passos" and "nao-existe" in plano["fora"]["CT-03"]
    assert not _escritas()


def test_so_publica_o_que_passou(cfg):
    """0042 F: o Azure só recebe caso com teste que funciona."""
    c = rg.cliente(cfg)

    def fora():
        plano = cs.montar(cfg, "200", c)
        assert not plano["itens"]
        return plano["fora"]["CT-01"]
    _ultima(cfg, {"CT-01 a": "unexpected"})
    assert "não passou" in fora() and "aluno" in fora()
    _ultima(cfg, {"CT-01 a": "skipped"})
    assert "não rodou" in fora()
    _ultima(cfg, {"CT-09 z": "expected"})
    assert "não rodou" in fora()
    (cfg.dir_pbi("200") / "ultima.txt").unlink()
    with pytest.raises(ErroConfig, match="qa executar 200"):
        cs.montar(cfg, "200", c)
    # passou num perfil e falhou em outro: não vai
    pasta = cfg.dir_pbi("200") / "20261223-100000"
    _ultima(cfg, {"CT-01 a": "expected"})
    um = json.loads((pasta / "relatorio.json").read_text(encoding="utf-8"))
    _rel(pasta, {"CT-01 a": "unexpected"}, "docente")
    dois = json.loads((pasta / "relatorio.json").read_text(encoding="utf-8"))
    (pasta / "relatorio.json").write_text(json.dumps({"suites": um["suites"] + dois["suites"]}), encoding="utf-8")
    assert "docente" in fora() and "aluno" not in fora()
    # pulado num perfil não impede: ele não rodou ali
    _rel(pasta, {"CT-01 a": "skipped"}, "docente")
    dois = json.loads((pasta / "relatorio.json").read_text(encoding="utf-8"))
    (pasta / "relatorio.json").write_text(json.dumps({"suites": um["suites"] + dois["suites"]}), encoding="utf-8")
    assert [i["caso"] for i in cs.montar(cfg, "200", c)["itens"]] == ["CT-01"]
    assert not _escritas()


def test_reprovou_depois_do_plano_recusa(cfg):
    c = rg.cliente(cfg)
    plano = cs.montar(cfg, "200", c)
    cs.gravar(cfg, plano)
    _ultima(cfg, {"CT-01 a": "unexpected"})
    with pytest.raises(ErroTrava, match="mudaram"):
        cs.aplicar(cfg, "200", plano["hash"], c)
    assert not _escritas()


def test_publica_liga_a_pbi_e_guarda_o_id(cfg):
    c = rg.cliente(cfg)
    plano = cs.montar(cfg, "200", c)
    cs.gravar(cfg, plano)
    assert cs.aplicar(cfg, "200", plano["hash"], c) == ["  OK CT-01 -> caso 6000"]
    wi = fake_ado.ESTADO["wi"][6000]
    assert wi["fields"]["System.Title"] == "Validar itens da home" and wi["fields"]["System.IterationPath"] == "Demo\\Sprint 1"
    assert wi["relations"][0]["rel"].endswith("TestedBy-Reverse") and wi["relations"][0]["url"].endswith("/200")
    assert cs.passos_de_xml(wi["fields"]["Microsoft.VSTS.TCM.Steps"]) == [
        "Dado que o aluno (**aluno@exemplo.com**) está na **Home**", "Quando a lista tem 2 < 3 itens",
        "Então deve aparecer o total"]
    assert wi["fields"]["System.Description"] == "<div>PBI #200 · Cobre: CA001, RGN002</div><div>Massa: 3 itens</div>"
    assert "anotação" not in json.dumps(wi, ensure_ascii=False)
    assert fake_ado.ESTADO["ultima_suite"][0]["pointAssignments"] == [{"configurationId": 86}]
    assert cs.ler_ids(cfg, "200") == {"CT-01": 6000} == rg.carregar_mapa(cfg, "200")
    # de novo: nada a fazer, e o hash antigo não vale mais
    assert "já publicado" in cs.montar(cfg, "200", c)["fora"]["CT-01"]
    with pytest.raises(ErroTrava, match="mudaram"):
        cs.aplicar(cfg, "200", plano["hash"], c)


def test_caso_mudou_depois_do_plano_recusa(cfg):
    c = rg.cliente(cfg)
    plano = cs.montar(cfg, "200", c)
    cs.gravar(cfg, plano)
    with pytest.raises(ErroTrava, match="não é o do último plano"):
        cs.aplicar(cfg, "200", "000000000000", c)
    (cfg.raiz / "testes/200/casos.md").write_text(MD.replace("o total", "outra coisa"), encoding="utf-8")
    with pytest.raises(ErroTrava, match="mudaram"):
        cs.aplicar(cfg, "200", plano["hash"], c)
    assert not _escritas()


def test_queda_no_meio_nao_duplica(cfg):
    c = rg.cliente(cfg)
    plano = cs.montar(cfg, "200", c)
    cs.gravar(cfg, plano)
    fake_ado.ESTADO["falhar_suite"] = True
    with pytest.raises(ErroApi):
        cs.aplicar(cfg, "200", plano["hash"], c)
    fake_ado.ESTADO["falhar_suite"] = False
    plano = cs.montar(cfg, "200", c)
    cs.gravar(cfg, plano)
    assert cs.aplicar(cfg, "200", plano["hash"], c) == ["  OK CT-01 -> caso 6000"]
    assert 6001 not in fake_ado.ESTADO["wi"] and fake_ado.ESTADO["suites"][11] == [6000]


def test_titulo_igual_na_suite_nao_cria_outro(cfg):
    (cfg.raiz / "testes/200/casos.md").write_text("Suíte: cheia\n## CT-01 validar  LISTA\n- Passos:\n  - Quando abrir\n", encoding="utf-8")
    plano = cs.montar(cfg, "200", rg.cliente(cfg))
    assert not plano["itens"] and "CT-01: 5001" in plano["fora"]["CT-01"]


def test_suite_com_mais_de_uma_pagina(cfg):
    assert list(rg.cliente(cfg).casos_da_suite(10)) == [5001, 5002, 5003]


def test_importar_sem_sobrescrever(cfg):
    c = rg.cliente(cfg)
    arq, novos, _ = cs.importar(cfg, "200", c)
    assert arq.name == "casos-importados.md" and novos == 1
    assert (cfg.raiz / "testes/200/casos.md").read_text(encoding="utf-8") == MD
    lido = cs.ler_md(arq.read_text(encoding="utf-8"))[0]
    assert (lido.id, lido.titulo, lido.cobre) == ("CT-04", "Validar lista", "CA001, RGN002")  # CT-01 a 03 já existem
    assert lido.passos == ["Quando abrir a **lista**", "Resultado esperado: A lista & o total aparecem"]
    assert cs.importar(cfg, "200", c)[1:] == (0, 1)
    with pytest.raises(ErroTrava, match="não são casos"):
        cs.importar(cfg, "200", c, ids=[101])
    assert not _escritas()


def test_cobertura(cfg, capsys):
    (cfg.raiz / "testes/200/casos-ado.yaml").write_text("CT-01: 1\nCT-02: 2\n", encoding="utf-8")
    (cfg.raiz / "testes/200/200.spec.ts").write_text("test('CT-01 a', async () => {});\n// CT-02 depois", encoding="utf-8")
    assert cli.main(["cobertura"]) == 0
    out = capsys.readouterr().out
    assert "1 de 2" in out and "200: faltam 1 de 2 (CT-02)" in out


# ---------- regressão ----------

def _rel(pasta: Path, casos: dict[str, str], perfil: str) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "relatorio.json").write_text(json.dumps({"suites": [{"title": "x", "specs": [
        {"title": t, "tests": [{"projectName": perfil, "status": s, "results": [
            {"duration": 5, "error": {"message": "expect(x) ruim"}} if s == "unexpected" else {"duration": 5}]}]}
        for t, s in casos.items()]}]}), encoding="utf-8")


def _ultima(cfg, casos, perfil="aluno"):
    _rel(cfg.dir_pbi("200") / "20261223-100000", casos, perfil)
    (cfg.dir_pbi("200") / "ultima.txt").write_text("20261223-100000", encoding="utf-8")


def test_promover_soma_e_recusa_reprovada(cfg):
    _ultima(cfg, {"CT-01 a": "expected", "CT-02 b": "skipped"})
    entrada, fora = rgs.promover(cfg, "200")
    assert entrada["perfis"] == {"aluno": ["CT-01"]} and fora == {"CT-02 b [aluno]": "pulado"}
    _ultima(cfg, {"CT-03 c": "expected"}, "docente")
    assert rgs.promover(cfg, "200")[0]["perfis"] == {"aluno": ["CT-01"], "docente": ["CT-03"]}
    _ultima(cfg, {"CT-01 a": "unexpected"})
    with pytest.raises(ErroConfig, match="reprovada"):
        rgs.promover(cfg, "200")


def test_regressao_nova_antiga_e_sumida(cfg, monkeypatch, capsys):
    _ultima(cfg, {"CT-01 a": "expected", "CT-02 b": "expected", "CT-03 c": "expected"})
    rgs.promover(cfg, "200")
    hoje = {"CT-01 a": "expected", "CT-02 b": "unexpected"}
    greps = []

    def falso(cfg_, pbi, perfis, pasta, headed=False, grep=None):
        greps.append(grep)
        _rel(pasta, hoje, perfis[0].nome)
        return 0, []
    monkeypatch.setattr(ex, "executar_testes", falso)
    monkeypatch.setattr(ex, "precisa_login", lambda *a: False)
    dados, pasta = rgs.rodar(cfg)
    assert "CT\\-01" in greps[0] and "CT\\-03" in greps[0]
    assert {r["caso"]: (r["status"], r.get("nova"), r.get("tipo")) for r in dados["resultados"]} == {
        "CT-01": ("passou", None, None), "CT-02": ("falhou", True, "asserção"), "CT-03": ("falhou", True, "sumiu")}
    j = ET.parse(pasta / "junit.xml").getroot()
    assert (j.get("tests"), j.get("failures")) == ("3", "2")
    monkeypatch.setattr(rgs, "datetime", type("D", (), {"now": staticmethod(lambda: __import__("datetime").datetime(2027, 1, 1))}))
    hoje.update({"CT-03 c": "unexpected"})
    assert cli.main(["regressao"]) == 1
    out = capsys.readouterr().out
    assert "2 falharam (0 nova(s))" in out and "já vinha 200 CT-02" in out
    assert (cfg.dir_pbi("200") / "ultima.txt").read_text() == "20261223-100000"  # a evidência da PBI não muda
    assert not _escritas()


def test_regressao_login_falhou_reprova(cfg, monkeypatch):
    _ultima(cfg, {"CT-01 a": "expected"})
    rgs.promover(cfg, "200")
    monkeypatch.setattr(ex, "precisa_login", lambda *a: True)
    monkeypatch.setattr(ex, "login", lambda *a, **k: (1, []))
    dados, _ = rgs.rodar(cfg)
    assert dados["resultados"][0]["tipo"] == "sessão/login"
