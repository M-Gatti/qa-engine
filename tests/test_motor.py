"""Testes sem navegador: config, relatório, ordem de vídeos, plano/hash, travas do cliente e do aplicar."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

RAIZ_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ_REPO / "demo"))

import fake_ado  # noqa: E402

from qa_engine import cli, plano as pl, relatorio as rl  # noqa: E402
from qa_engine.ado import AdoCliente, ErroTrava  # noqa: E402
from qa_engine.config import ErroConfig, carregar, ler_env  # noqa: E402
from qa_engine.evidencias import videos_em_ordem  # noqa: E402

PORTA = 8799


# ---------- apoio ----------

def relatorio_fake(base: Path) -> Path:
    def teste(perfil, status, inicio, erro=None, video=None):
        res = {"status": "passed" if status == "expected" else "failed", "duration": 1000, "startTime": inicio,
               "attachments": [{"name": "video", "contentType": "video/webm", "path": video}] if video else []}
        if erro:
            res["error"] = {"message": "\x1b[31mError: expect(locator).toBeVisible()\x1b[39m\n\nLocator: x"}
        return {"projectName": perfil, "status": status, "results": [res]}

    for n in ("a1", "a2", "d1", "d2"):
        (base / f"{n}.webm").write_bytes(b"v")
    dados = {
        "stats": {"duration": 4321},
        "suites": [{
            "title": "x.spec.ts", "file": "x.spec.ts", "specs": [],
            "suites": [{
                "title": "PBI 1", "file": "x.spec.ts",
                "specs": [
                    {"title": "CT-02 segundo", "tests": [
                        teste("aluno", "expected", "2026-12-03T10:00:05Z", video=str(base / "a2.webm")),
                        teste("docente", "unexpected", "2026-12-03T10:00:15Z", erro=True, video=str(base / "d2.webm")),
                    ]},
                    {"title": "CT-01 primeiro", "tests": [
                        teste("aluno", "expected", "2026-12-03T10:00:00Z", video=str(base / "a1.webm")),
                        teste("docente", "expected", "2026-12-03T10:00:10Z", video=str(base / "d1.webm")),
                    ]},
                ],
            }],
        }],
    }
    caminho = base / "relatorio.json"
    caminho.write_text(json.dumps(dados), encoding="utf-8")
    return caminho


@pytest.fixture
def projeto(tmp_path, monkeypatch):
    (tmp_path / "qa.config.yaml").write_text(
        f"""projeto: t
base_url: http://localhost:1
perfis:
  - nome: aluno
    usuario_env: U1
    senha_env: S1
ado:
  url_base: http://127.0.0.1:{PORTA}
  organizacao: org
  projeto: proj
  pat_env: PAT_T
  limite_anexo_mb: 1
""", encoding="utf-8")
    (tmp_path / ".env").write_text("U1=u\nS1='s s'\nPAT_T=tok\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PAT_T", raising=False)
    return tmp_path


@pytest.fixture(scope="module")
def ado():
    srv = fake_ado.iniciar(PORTA)
    yield fake_ado.ESTADO
    srv.shutdown()


def evidencias(projeto: Path, pbi="P1", arquivos=None):
    pasta = projeto / "saida" / pbi / "evidencias"
    pasta.mkdir(parents=True, exist_ok=True)
    for nome, conteudo in (arquivos or {"P1_resumo.pdf": b"pdf", "P1_web_aluno.webm": b"video"}).items():
        (pasta / nome).write_bytes(conteudo)
    return pasta


# ---------- config ----------

def test_env_aspas_e_comentarios(tmp_path):
    p = tmp_path / ".env"
    p.write_text("# c\nA=1\nexport B=\"dois dois\"\n\nC='x'\nsem_igual\n", encoding="utf-8")
    assert ler_env(p) == {"A": "1", "B": "dois dois", "C": "x"}


def test_config_carrega_e_escolhe_perfis(projeto):
    cfg = carregar()
    assert cfg.base_url == "http://localhost:1"
    assert [p.nome for p in cfg.escolher_perfis(None)] == ["aluno"]
    with pytest.raises(ErroConfig):
        cfg.escolher_perfis("docente")


def test_config_sem_base_url(tmp_path):
    (tmp_path / "qa.config.yaml").write_text("perfis: [a]\nbase_url_env: NAO_EXISTE_X\n", encoding="utf-8")
    with pytest.raises(ErroConfig):
        carregar(tmp_path)


# ---------- relatório ----------

def test_relatorio_resumo_por_perfil(tmp_path):
    r = rl.ler(relatorio_fake(tmp_path))
    assert len(r.casos) == 4 and not r.aprovado
    assert r.placar() == "3/4 passaram, 1 falharam"
    assert r.falhas[0].erro == "Error: expect(locator).toBeVisible()"  # sem ANSI, 1ª linha
    assert r.falhas[0].titulo == "PBI 1 › CT-02 segundo"
    linhas = rl.linhas_resumo(r)
    assert any(l.strip().startswith("FALHA docente") for l in linhas)
    assert len(linhas) <= 15


def test_videos_na_ordem_de_execucao(tmp_path):
    r = rl.ler(relatorio_fake(tmp_path))
    por = r.por_perfil()
    assert [p.name for p in videos_em_ordem(por["aluno"])] == ["a1.webm", "a2.webm"]
    assert [p.name for p in videos_em_ordem(por["docente"])] == ["d1.webm", "d2.webm"]


# ---------- cliente: travas ----------

def test_cliente_travas(ado):
    c = AdoCliente(f"http://127.0.0.1:{PORTA}", "org", "proj", "segredo", {101})
    assert "segredo" not in repr(c)
    with pytest.raises(ErroTrava):
        c._req("DELETE", c._url("wit/workitems/101"))
    with pytest.raises(ErroTrava):
        c._req("GET", "http://outro-host/org/proj/_apis/x")
    with pytest.raises(ErroTrava):
        c._req("GET", f"http://127.0.0.1:{PORTA}/org/outro/_apis/wit/workitems/101")
    with pytest.raises(ErroTrava):
        c.work_item(102)
    with pytest.raises(ErroTrava):
        AdoCliente(f"http://127.0.0.1:{PORTA}", "org", "proj", "", {101})
    assert not [m for m in ado["metodos"] if m[0] == "DELETE"]


# ---------- plano e aplicar ----------

def test_plano_hash_deterministico_e_muda_com_arquivo(projeto, ado):
    fake_ado.resetar()
    evidencias(projeto)
    cfg = carregar()
    h1 = pl.montar(cfg, "P1", 101).hash
    assert h1 == pl.montar(cfg, "P1", 101).hash
    (projeto / "saida/P1/evidencias/P1_resumo.pdf").write_bytes(b"outro")
    assert pl.montar(cfg, "P1", 101).hash != h1


def test_plano_bloqueia_tipo_tamanho_e_vazio(projeto, ado):
    fake_ado.resetar()
    cfg = carregar()
    assert any("nenhuma evidência" in b for b in pl.montar(cfg, "P1", 101).bloqueios)
    evidencias(projeto, arquivos={"grande.webm": b"x" * (1024 * 1024 + 1)})
    assert any("limite" in b for b in pl.montar(cfg, "P1", 101).bloqueios)
    assert any("'Bug'" in b for b in pl.montar(cfg, "P1", 102).bloqueios)


def test_aplicar_fluxo_completo_e_travas(projeto, ado):
    fake_ado.resetar()
    evidencias(projeto)
    cfg = carregar()
    plano = pl.montar(cfg, "P1", 101)
    pl.gravar(cfg, plano)

    with pytest.raises(ErroTrava, match="não é o do plano"):
        pl.aplicar(cfg, "P1", "000000000000")

    arq = projeto / "saida/P1/evidencias/P1_web_aluno.webm"
    arq.write_bytes(b"trocado")
    with pytest.raises(ErroTrava, match="mudou"):
        pl.aplicar(cfg, "P1", plano.hash)
    arq.write_bytes(b"video")

    linhas = pl.aplicar(cfg, "P1", plano.hash)
    assert linhas == ["  OK P1_resumo.pdf", "  OK P1_web_aluno.webm"]
    rels = fake_ado.ESTADO["wi"][101]["relations"]
    assert sorted(r["attributes"]["name"] for r in rels) == ["P1_resumo.pdf", "P1_web_aluno.webm"]
    assert len(fake_ado.ESTADO["historico"]) == 1

    with pytest.raises(ErroTrava, match="já foi aplicado"):
        pl.aplicar(cfg, "P1", plano.hash)
    novo = pl.montar(cfg, "P1", 101)
    assert {a["acao"] for a in novo.arquivos} == {"pular"}
    assert novo.bloqueios


def test_cli_codigos_de_saida(projeto, ado, capsys):
    fake_ado.resetar()
    assert cli.main(["plano", "P1", "--task", "101"]) == 2  # sem evidência
    evidencias(projeto)
    assert cli.main(["plano", "P1", "--task", "101"]) == 0
    saida = capsys.readouterr().out
    assert "hash:" in saida and "tok" not in saida
    assert len(saida.strip().splitlines()) <= 25
    assert cli.main(["aplicar", "P1", "--hash", "zzz"]) == 2
    assert cli.main(["executar", "P9"]) == 2  # sem testes
    assert cli.main(["status", "P1"]) == 0
