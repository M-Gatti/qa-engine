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


# ---------- v0.2: filtros, sessões compartilhadas, login do projeto, travas da Task ----------

from qa_engine import executar as ex  # noqa: E402


def test_filtro_por_perfil(tmp_path):
    f = {"ignorar": ["CT-10"], "cliente": {"exceto": ["CT-09"]}, "docente": {"so": ["CT-01", "CT-02"]}}
    assert ex.args_filtro(f, "cliente") == ["--grep-invert", r"\bCT\-10\b|\bCT\-09\b"]
    assert ex.args_filtro(f, "docente") == ["--grep", r"\bCT\-01\b|\bCT\-02\b", "--grep-invert", r"\bCT\-10\b"]
    assert ex.args_filtro({}, "x") == []


def test_perfis_da_pbi_e_sessoes_compartilhadas(tmp_path, monkeypatch):
    (tmp_path / "qa.config.yaml").write_text("""base_url: http://x
perfis:
  - nome: cliente
  - nome: gestor-vendas
    sessao: gestor
    env: {PERFIL_ATIVO: gestor-vendas}
  - nome: gestor-compras
    sessao: gestor
""", encoding="utf-8")
    (tmp_path / "testes/P1").mkdir(parents=True)
    (tmp_path / "testes/P1/perfis.yaml").write_text("perfis: [gestor-vendas, gestor-compras]\n", encoding="utf-8")
    cfg = carregar(tmp_path)
    assert cfg.perfil("gestor-vendas").env == {"PERFIL_ATIVO": "gestor-vendas"}
    assert [p.nome for p in ex.perfis_da_pbi(cfg, "P1", None)] == ["gestor-vendas", "gestor-compras"]
    assert [p.nome for p in ex.perfis_da_pbi(cfg, "P2", None)] == ["cliente", "gestor-vendas", "gestor-compras"]
    assert [p.sessao for p in ex.sessoes(cfg.perfis)] == ["cliente", "gestor"]


def test_login_por_comando_do_projeto(tmp_path, monkeypatch):
    script = tmp_path / "login.py"
    script.write_text(
        "import os, pathlib, json\n"
        "s = os.environ['PERFIL_ATIVO']\n"
        "assert os.environ.get('SENHA_X') == 'segredo'\n"
        "p = pathlib.Path('.auth') / (s + '.json'); p.parent.mkdir(exist_ok=True)\n"
        "p.write_text(json.dumps({'renovou': os.environ.get('RENOVAR_SESSAO', '')}))\n", encoding="utf-8")
    (tmp_path / "qa.config.yaml").write_text(f"""base_url: http://x
login:
  comando: '"{sys.executable}" login.py'
  env: {{PERFIL_ATIVO: "{{sessao}}"}}
  renovar_env: {{RENOVAR_SESSAO: "1"}}
perfis:
  - nome: a
  - nome: b1
    sessao: b
  - nome: b2
    sessao: b
""".replace("\\", "/"), encoding="utf-8")
    (tmp_path / ".env").write_text("SENHA_X=segredo\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    cfg = carregar(tmp_path)
    cod, linhas = ex.login(cfg, cfg.perfis)
    assert cod == 0 and sum("login feito" in l for l in linhas) == 2  # a e b, não b1 e b2
    cod, linhas = ex.login(cfg, cfg.perfis)
    assert sum("sessão válida" in l for l in linhas) == 2
    cod, _ = ex.login(cfg, cfg.perfis, forcar=True)
    assert json.loads((tmp_path / ".auth/b.json").read_text())["renovou"] == "1"


def test_sessao_com_expiracao_gravada(projeto):
    cfg = carregar()
    (projeto / ".auth").mkdir()
    (projeto / ".auth/aluno.json").write_text(json.dumps({"qa_expira_em": 1000}), encoding="utf-8")
    assert not ex.sessao_valida(cfg, "aluno")  # arquivo novo, mas o token já venceu
    (projeto / ".auth/aluno.json").write_text(json.dumps({"qa_expira_em": 4102444800000}), encoding="utf-8")
    assert ex.sessao_valida(cfg, "aluno")


def test_prefixo_do_titulo_e_rev(projeto, ado):
    fake_ado.resetar()
    cfg_txt = (projeto / "qa.config.yaml").read_text(encoding="utf-8") + '  prefixo_titulo: "[QA]"\n'
    (projeto / "qa.config.yaml").write_text(cfg_txt, encoding="utf-8")
    evidencias(projeto)
    cfg = carregar()
    assert any("[QA]" in b for b in pl.montar(cfg, "P1", 103).bloqueios)
    assert not pl.montar(cfg, "P1", 101).bloqueios
    c = pl.cliente(cfg, 101)
    with pytest.raises(Exception, match="412"):
        c.ligar_anexos(101, [], "x", rev=99)


def test_setup_com_pasta_editor_e_login_proprio(tmp_path):
    from qa_engine.setup import copiar_modelos
    proj = tmp_path / "harness"
    proj.mkdir()
    (proj / "qa.config.yaml").write_text('pasta_editor: ".."\nbase_url: http://x\nperfis: [a]\nlogin: {comando: "x"}\n',
                                         encoding="utf-8")
    (proj / "playwright.config.ts").write_text("// do projeto", encoding="utf-8")
    copiar_modelos(proj)
    tarefas = json.loads((tmp_path / ".vscode/tasks.json").read_text(encoding="utf-8"))
    t = tarefas["tasks"][0]
    assert t["options"]["cwd"] == "${workspaceFolder}/harness"
    assert t["windows"]["command"] == "${workspaceFolder}\\harness\\.venv\\Scripts\\qa.exe"
    assert (tmp_path / ".cursor/rules/qa.mdc").exists() and (tmp_path / ".cursorignore").exists()
    assert (proj / "qa.playwright.config.ts").exists()
    assert (proj / "playwright.config.ts").read_text(encoding="utf-8") == "// do projeto"  # intocado
    assert not (proj / "login").exists()  # login próprio: sem modelo


def test_novo_usa_modelo_do_projeto(projeto, capsys):
    (projeto / "testes").mkdir()
    (projeto / "testes/_modelo.spec.ts").write_text("// modelo {pbi}\n", encoding="utf-8")
    assert cli.main(["novo", "P7"]) == 0
    assert (projeto / "testes/P7/P7.spec.ts").read_text(encoding="utf-8") == "// modelo P7\n"


def test_login_que_trava_para_no_tempo_limite(tmp_path, monkeypatch):
    (tmp_path / "qa.config.yaml").write_text(f"""base_url: http://x
login:
  comando: '"{sys.executable}" -c "import time; time.sleep(30)"'
  limite_s: 1
perfis: [a]
""".replace("\\\\", "/"), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    cfg = carregar(tmp_path)
    cod, linhas = ex.login(cfg, cfg.perfis)
    assert cod == 1 and "tempo limite" in linhas[0]


def test_setup_sem_regra_do_cursor(tmp_path):
    from qa_engine.setup import copiar_modelos
    (tmp_path / "qa.config.yaml").write_text("regra_cursor: false\nbase_url: http://x\nperfis: [a]\n", encoding="utf-8")
    copiar_modelos(tmp_path)
    assert not (tmp_path / ".cursor/rules/qa.mdc").exists() and (tmp_path / ".vscode/tasks.json").exists()


def test_nova_mesmos_casos_por_perfil_e_custo(projeto, capsys):
    assert cli.main(["nova", "P8", "--perfis", "a,b"]) == 0
    spec = (projeto / "testes/P8/P8.spec.ts").read_text(encoding="utf-8")
    assert "'a': {}," in spec and "'b': {}," in spec and "ESPERADO[perfil]" in spec
    assert (projeto / "testes/P8/perfis.yaml").read_text(encoding="utf-8") == "perfis: [a,b]\n"
    assert "1-pbi.md" in capsys.readouterr().out
    assert cli.main(["custo", "P8", "2", "40000", "25"]) == 0
    assert "PBI P8: 2 prompt(s), 40000 tokens, 25 min" in capsys.readouterr().out


def test_copiar_pbi_parecida(projeto, capsys):
    o = projeto / "testes/P1"; o.mkdir(parents=True)
    (o / "P1.spec.ts").write_text("test.describe('PBI P1')", encoding="utf-8")
    (o / "casos-ia.md").write_text("x", encoding="utf-8")
    assert cli.main(["copiar", "P1", "P2", "--perfis", "a"]) == 0
    d = projeto / "testes/P2"
    assert (d / "P2.spec.ts").read_text(encoding="utf-8") == "test.describe('PBI P2')"
    assert not (d / "casos-ia.md").exists() and (d / "perfis.yaml").read_text(encoding="utf-8") == "perfis: [a]\n"
    assert cli.main(["copiar", "P1", "P2"]) == 1
