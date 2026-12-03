"""v0.3: categorias de falha, histórico, instáveis, resumo, limpeza com hash e perfil sem login."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "demo"))
import fake_ado  # noqa: E402

from qa_engine import analise as an, cli, executar as ex, limpar as lp, plano as pl  # noqa: E402
from qa_engine.ado import ErroTrava  # noqa: E402
from qa_engine.config import carregar  # noqa: E402

PORTA = 8798


@pytest.mark.parametrize("erro,esperado", [
    ("Error: expect(locator).toBeVisible() failed\nLocator: getByText('Aula')", "elemento não encontrado"),
    ("Error: expect(received).toBe(expected)\nExpected: 3\nReceived: 2", "asserção"),
    ("TimeoutError: page.goto: Timeout 15000ms exceeded.", "tempo esgotado"),
    ("Error: page.goto: net::ERR_CONNECTION_REFUSED at http://x", "rede/servidor"),
    ("Error: login do papel estudante não concluiu", "sessão/login"),
    ("Error: ENOENT: no such file '.auth/docente.json'", "sessão/login"),
    ("Error: massa do AT-010 ainda não foi criada", "massa/dados"),
    ("Error: algo inesperado", "outro"),
    ("", "outro"),
])
def test_categorias(erro, esperado):
    assert an.categorizar(erro) == esperado


def _hist(status_por_exec):
    itens = []
    for i, sts in enumerate(status_por_exec):
        for teste, st in sts.items():
            itens.append({"data": f"2026-12-0{i + 1}T10:00", "execucao": f"e{i}", "pbi": "P", "perfil": "a",
                          "teste": teste, "status": st, "categoria": "asserção" if st == "falhou" else "",
                          "duracao_ms": 1})
    return itens


def test_instaveis_e_recorrentes():
    h = _hist([{"A": "passou", "B": "falhou", "C": "passou"},
               {"A": "falhou", "B": "falhou", "C": "instavel"},
               {"A": "passou", "B": "falhou", "C": "passou"}])
    assert an.instaveis(h) == [("a", "A"), ("a", "C")]
    assert an.recorrentes(h) == [("a", "B", "asserção")]


@pytest.fixture
def projeto(tmp_path, monkeypatch):
    (tmp_path / "qa.config.yaml").write_text(f"""base_url: http://x
perfis: [visitante]
ado:
  url_base: http://127.0.0.1:{PORTA}
  organizacao: org
  projeto: proj
  pat_env: PAT_T
""", encoding="utf-8")
    (tmp_path / ".env").write_text("PAT_T=tok\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture(scope="module")
def ado():
    srv = fake_ado.iniciar(PORTA)
    yield fake_ado.ESTADO
    srv.shutdown()


def test_resumo_do_periodo(projeto):
    cfg = carregar()
    pasta = cfg.dir_pbi("P1")
    pasta.mkdir(parents=True)
    from datetime import datetime
    agora = datetime.now().isoformat(timespec="minutes")
    linhas = [{"data": agora, "execucao": "x", "pbi": "P1", "perfil": "a", "teste": "T1", "status": "passou",
               "categoria": "", "duracao_ms": 1},
              {"data": agora, "execucao": "x", "pbi": "P1", "perfil": "a", "teste": "T2", "status": "falhou",
               "categoria": "tempo esgotado", "duracao_ms": 1},
              {"data": "2020-01-01T00:00", "execucao": "velha", "pbi": "P1", "perfil": "a", "teste": "T1",
               "status": "falhou", "categoria": "outro", "duracao_ms": 1}]
    (pasta / "historico.jsonl").write_text("".join(json.dumps(l) + "\n" for l in linhas), encoding="utf-8")
    texto, dados = an.resumo_periodo(cfg, 1)
    assert dados["execucoes"] == 1 and dados["testes"] == 2 and dados["falharam"] == 1
    assert "tempo esgotado 1" in "\n".join(texto)
    assert len(texto) <= 15
    md, h = an.gravar_resumo(cfg, texto, dados)
    assert md.exists() and "<ul>" in h.read_text(encoding="utf-8")


def test_perfil_sem_login(projeto):
    cfg = carregar()
    cod, linhas = ex.login(cfg, cfg.perfis)
    assert cod == 0 and "sem login" in linhas[0]


def _anexar(nome: str, conteudo: bytes, wi: int = 101):
    aid = f"id-{nome}"
    fake_ado.ESTADO["anexos"][aid] = (nome, conteudo)
    fake_ado.ESTADO["wi"][wi]["relations"].append(
        {"rel": "AttachedFile", "url": f"http://x/{aid}", "attributes": {"name": nome, "resourceSize": len(conteudo)}})


def test_limpar_so_o_que_esta_na_task(projeto, ado):
    fake_ado.resetar()
    cfg = carregar()
    base = cfg.dir_pbi("P1")
    (base / "evidencias").mkdir(parents=True)
    (base / "evidencias/P1_resumo_20261201-1000.pdf").write_bytes(b"pdf")
    (base / "evidencias/nao_enviado.webm").write_bytes(b"v")
    (base / "evidencias/tamanho_diferente.webm").write_bytes(b"local")
    velha = base / "20261201-100000"
    (velha / "aluno/test-results").mkdir(parents=True)
    (velha / "aluno/test-results/video.webm").write_bytes(b"x" * 10)
    atual = base / "20261202-100000"
    atual.mkdir()
    (atual / "relatorio.json").write_text("{}", encoding="utf-8")
    (base / "ultima.txt").write_text(atual.name, encoding="utf-8")
    (base / "historico.jsonl").write_text("", encoding="utf-8")
    _anexar("P1_resumo_20261201-1000.pdf", b"pdf")
    _anexar("tamanho_diferente.webm", b"outro conteudo")
    _anexar("P1_web_aluno_20261202-1000.webm", b"v")  # a última execução também foi anexada, mas fica

    cli_ = pl.cliente(cfg, 101)
    plano = lp.montar(cfg, "P1", 101, cli_)
    assert [a["caminho"] for a in plano["arquivos"]] == ["saida/P1/evidencias/P1_resumo_20261201-1000.pdf"]
    assert [p["caminho"] for p in plano["pastas"]] == ["saida/P1/20261201-100000"]
    lp.gravar(cfg, plano, None)

    with pytest.raises(ErroTrava, match="não é o do plano"):
        lp.aplicar(cfg, "P1", "000000000000", lambda t: pl.cliente(cfg, t))
    (base / "evidencias/P1_resumo_20261201-1000.pdf").write_bytes(b"pdf mudou")  # agora não bate mais
    with pytest.raises(ErroTrava, match="mudou"):
        lp.aplicar(cfg, "P1", plano["hash"], lambda t: pl.cliente(cfg, t))
    (base / "evidencias/P1_resumo_20261201-1000.pdf").write_bytes(b"pdf")

    n, total = lp.aplicar(cfg, "P1", plano["hash"], lambda t: pl.cliente(cfg, t))
    assert n == 2
    assert not (base / "evidencias/P1_resumo_20261201-1000.pdf").exists() and not velha.exists()
    for fica in ["evidencias/nao_enviado.webm", "evidencias/tamanho_diferente.webm", "20261202-100000",
                 "historico.jsonl"]:
        assert (base / fica).exists(), fica
    assert not [m for m in fake_ado.ESTADO["metodos"] if m[0] != "GET"]  # só leitura no Azure


def test_limpar_recusa_pastas_protegidas(projeto, ado):
    fake_ado.resetar()
    cfg = carregar()
    for pasta in [".auth", "casos", "..", "testes/P1"]:
        (projeto / pasta).mkdir(parents=True, exist_ok=True)
        with pytest.raises(ErroTrava):
            lp.montar(cfg, "P1", 101, pl.cliente(cfg, 101), pasta)


def test_cli_limpar_sem_task_nem_hash(projeto, capsys):
    assert cli.main(["limpar", "P1"]) == 2
