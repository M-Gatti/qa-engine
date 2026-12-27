"""Spec 0055, parte B: qa baixar, qa bug, qa fechar, PBI quase igual e nenhum valor de projeto no código."""
from __future__ import annotations

import ast
import os
import re
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "demo"))
import fake_ado  # noqa: E402

from qa_engine import bug, cli, fechar, pbi as pb  # noqa: E402
from qa_engine.ado import AdoCliente, ErroTrava  # noqa: E402
from qa_engine.config import ErroConfig, carregar  # noqa: E402

PORTA = 8798
MOTOR = Path(__file__).resolve().parents[1] / "qa_engine"
BUG = """pbi: 201
titulo: Menu fora de ordem
ambiente: DEV
fluxo: |
  Entrar > Menu
  Abrir <menu>
atual: Itens trocados
esperado: Ordem do CA001
imagem: ev/print.png
anexos: ev/*.webm
relacionadas: [200]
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
perfis: [aluno, docente]
ado:
  url_base: http://127.0.0.1:{PORTA}
  organizacao: org
  projeto: proj
  pat_env: PAT_T
  prefixo_titulo: "[QA]"
  bug:
    titulo: "[{{ambiente}}] {{titulo}}"
    secoes: {{fluxo: Fluxo, imagem: Evidência, atual: Resultado atual, esperado: Resultado esperado}}
    campos: {{Microsoft.VSTS.Common.Priority: 2}}
  fechar:
    task: {{estado: Feita, comentario: true}}
    pbi: {{estado: Liberada, responsavel: ""}}
""", encoding="utf-8")
    (tmp_path / ".env").write_text("PAT_T=tok\n", encoding="utf-8")
    (tmp_path / "ev").mkdir()
    (tmp_path / "ev/print.png").write_bytes(b"png")
    (tmp_path / "ev/caso.webm").write_bytes(b"video")
    (tmp_path / "bug.yaml").write_text(BUG, encoding="utf-8")
    (tmp_path / "testes/201").mkdir(parents=True)
    (tmp_path / "testes/201/comentario.md").write_text("Validado na web.\n- CA001 <ok>\n- veja #200\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return carregar()


def _mudar(cfg, antes, depois, arquivo="qa.config.yaml"):
    arq = cfg.raiz / arquivo
    texto = arq.read_text(encoding="utf-8")
    assert antes in texto
    arq.write_text(texto.replace(antes, depois), encoding="utf-8")
    return carregar()


def _gravou() -> bool:
    return any(m == "PATCH" or (m == "POST" and "validateOnly=true" not in p) for m, p in fake_ado.ESTADO["metodos"])


def _wi(i):
    return fake_ado.ESTADO["wi"][i]["fields"]


# ---------- baixar ----------

def test_baixar_grava_o_texto_e_so_le(cfg, capsys):
    assert cli.main(["baixar", "201", "555"]) == 1  # a 555 não existe e não impede a 201
    texto = (cfg.raiz / "pbis/201.md").read_text(encoding="utf-8")
    assert "# PBI 201 - Menu do aluno" in texto and "Estado: Em teste" in texto
    assert "Como aluno, quero o menu\npara navegar\n[imagem]" in texto
    assert "- CA001 & ordem\n- CA002 ícone" in texto
    assert "555: ERRO" in capsys.readouterr().out
    assert not _gravou()


def test_limpeza_por_idade_so_apaga_o_que_foi_baixado(cfg):
    velho, _ = pb.baixar(cfg, "201")
    novo, _ = pb.baixar(cfg, "200")
    meu, nota = velho.with_name("300.md"), velho.with_name("notas.md")
    meu.write_text("anotação minha\n", encoding="utf-8")
    nota.write_text(velho.read_text(encoding="utf-8"), encoding="utf-8")
    antigo = time.time() - 16 * 86400
    for arq in (velho, meu, nota):
        os.utime(arq, (antigo, antigo))
    assert pb.limpar(cfg) == 1
    assert not velho.exists() and novo.exists() and meu.exists() and nota.exists()
    assert cli.main(["baixar", "--limpar"]) == 0
    assert not novo.exists() and meu.exists() and nota.exists()


@pytest.mark.parametrize("pasta", ["../fora", ".", "/tmp"])
def test_pasta_das_pbis_fica_dentro_do_projeto(cfg, pasta):
    cfg.ado["pbi"] = {"pasta": pasta}
    with pytest.raises(ErroConfig, match="dentro do projeto"):
        pb.pasta(cfg)


def test_campos_da_pbi_vem_da_configuracao(cfg):
    cfg.ado["pbi"] = {"pasta": "textos", "campos": {"Área": "System.AreaPath"}}
    arq, _ = pb.baixar(cfg, "201")
    assert arq.parent.name == "textos" and "## Área\nDemo" in arq.read_text(encoding="utf-8")
    assert "Descrição" not in arq.read_text(encoding="utf-8")


# ---------- qa novo: PBI quase igual ----------

def _texto_pbi(perfil, itens="início notas faltas agenda boletos cursos avisos ajuda sair perfil"):
    corpo = f"Como {perfil} quero ver o menu lateral com {itens} na ordem do protótipo e com o ícone de cada item destacado ao tocar"
    return f"# PBI x - Menu do {perfil}\n\n{pb.MARCA}hoje\n\n## Descrição\n{corpo}\n\n## Critérios de aceite\n(vazio)\n"


def test_novo_avisa_pbi_quase_igual(cfg, capsys):
    pasta = cfg.raiz / "pbis"
    pasta.mkdir()
    (pasta / "301.md").write_text(_texto_pbi("aluno"), encoding="utf-8")
    (pasta / "302.md").write_text(_texto_pbi("docente"), encoding="utf-8")
    (pasta / "303.md").write_text("# PBI 303\n\n## Descrição\n" + "Exportar o relatório mensal em planilha para a secretaria. " * 5, encoding="utf-8")
    assert cli.main(["novo", "302"]) == 0
    saida = capsys.readouterr().out
    assert "igual ao da PBI 301" in saida and "testes/301/" in saida and "ESPERADO" in saida and "303" not in saida
    assert cli.main(["novo", "303"]) == 0
    assert "AVISO" not in capsys.readouterr().out


def test_novo_nao_compara_pbi_sem_texto(cfg, capsys):
    (cfg.raiz / "pbis").mkdir()
    for n in ("301", "302"):
        (cfg.raiz / f"pbis/{n}.md").write_text(f"# PBI {n}\n\n## Descrição\n(vazio)\n\n## Critérios de aceite\n(vazio)\n", encoding="utf-8")
    assert cli.main(["novo", "302"]) == 0 and cli.main(["novo", "304"]) == 0
    assert "AVISO" not in capsys.readouterr().out


def test_copiar_nao_leva_o_comentario_de_fechamento(cfg):
    (cfg.raiz / "testes/201/casos.md").write_text("PBI 201", encoding="utf-8")
    assert cli.main(["copiar", "201", "202"]) == 0
    assert [p.name for p in (cfg.raiz / "testes/202").iterdir()] == ["casos.md"]


# ---------- bug ----------

def test_bug_plano_nao_grava_e_mostra_os_que_ja_existem(cfg, capsys):
    assert cli.main(["bug", "bug.yaml"]) == 0
    saida = capsys.readouterr().out
    assert "[DEV] Menu fora de ordem" in saida and "102" in saida and "--hash" in saida
    assert not _gravou()


def test_bug_criado_no_formato_da_configuracao(cfg, capsys):
    h = bug.planejar(cfg, Path("bug.yaml"))["hash"]
    assert cli.main(["bug", "bug.yaml", "--hash", h]) == 0
    novo = fake_ado.ESTADO["wi"][6000]
    f = novo["fields"]
    assert f["System.WorkItemType"] == "Bug" and f["System.Title"] == "[DEV] Menu fora de ordem"
    assert f["System.AreaPath"] == "Demo" and f["System.IterationPath"] == "Demo\\Sprint 1"
    assert f["Microsoft.VSTS.Common.Priority"] == 2
    texto = f["Microsoft.VSTS.TCM.ReproSteps"]
    assert re.findall(r"<b>(.+?):</b>", texto) == ["Fluxo", "Evidência", "Resultado atual", "Resultado esperado"]
    assert "Entrar &gt; Menu<br>Abrir &lt;menu&gt;" in texto and '<img src="http' in texto
    ligacoes = [(r["rel"].rsplit(".", 1)[-1], r["url"].rsplit("/", 1)[-1]) for r in novo["relations"][:2]]
    assert ligacoes == [("Hierarchy-Reverse", "201"), ("Related", "200")]
    assert [r["attributes"]["name"] for r in novo["relations"][2:]] == ["caso.webm"]
    # o mesmo arquivo não cria outro bug
    with pytest.raises(ErroTrava, match="já virou o bug 6000"):
        bug.aplicar(cfg, Path("bug.yaml"), h)
    with pytest.raises(ErroTrava, match="já virou o bug 6000"):
        bug.planejar(cfg, Path("bug.yaml"))


def test_bug_hash_errado_ou_plano_mudado_nao_grava(cfg):
    h = bug.planejar(cfg, Path("bug.yaml"))["hash"]
    with pytest.raises(ErroTrava, match="não é o do último plano"):
        bug.aplicar(cfg, Path("bug.yaml"), "0" * 12)
    (cfg.raiz / "ev/caso.webm").write_bytes(b"outro")
    with pytest.raises(ErroTrava, match="mudou desde a aprovação"):
        bug.aplicar(cfg, Path("bug.yaml"), h)
    assert not _gravou()


@pytest.mark.parametrize("antes, depois, motivo", [
    ("atual: Itens trocados", "atual: ''", "seção vazia no arquivo: atual"),
    ("atual: Itens trocados", "atual: x\nobservacao: y", "chave que não vai para o bug: observacao"),
    ("Itens trocados", "Falhou no Playwright", "cita playwright"),
    ("ev/print.png", "ev/nao-existe.png", "0 arquivo"),
    ("ev/*.webm", "ev/*", "2 arquivo"),
    ("ev/*.webm", "../*/ev/*.webm", "arquivo(s) no projeto"),
])
def test_bug_bloqueios(cfg, antes, depois, motivo):
    _mudar(cfg, antes, depois, "bug.yaml")
    (cfg.raiz.parent / "vizinho/ev").mkdir(parents=True, exist_ok=True)
    (cfg.raiz.parent / "vizinho/ev/fora.webm").write_bytes(b"x")
    plano = bug.planejar(cfg, Path("bug.yaml"))
    if "../" in depois:  # o que está fora do projeto nunca entra
        assert all("fora.webm" != a["nome"] for a in plano["arquivos"])
        return
    assert any(motivo in b for b in plano["bloqueios"]), plano["bloqueios"]
    with pytest.raises(ErroTrava, match="bloqueado"):
        bug.aplicar(cfg, Path("bug.yaml"), plano["hash"])
    assert not _gravou()


def test_bug_repetido_ou_recusado_pelo_azure(cfg):
    _wi(102)["System.Title"] = "[dev] menu fora de ordem"
    assert "já tem o bug 102" in bug.planejar(cfg, Path("bug.yaml"))["bloqueios"][0]
    _wi(102)["System.Title"] = "outro"
    fake_ado.ESTADO["recusar_criacao"] = True
    assert "campo vazio" in bug.planejar(cfg, Path("bug.yaml"))["bloqueios"][0]
    assert not _gravou()


# ---------- fechar ----------

def test_fechar_plano_nao_grava(cfg, capsys):
    assert cli.main(["fechar", "201", "--task", "104"]) == 0
    saida = capsys.readouterr().out
    assert "A fazer > Feita" in saida and "Em teste > Liberada" in saida
    assert "Pessoa QA > ninguém" in saida and "Pessoa QA (fica)" in saida and "cita #200" in saida
    assert not _gravou()


def test_fechar_grava_confere_e_nao_repete(cfg, capsys):
    h = fechar.planejar(cfg, "201", 104)["hash"]
    assert cli.main(["fechar", "201", "--hash", h]) == 0
    assert _wi(104)["System.State"] == "Feita" and _wi(104)["System.AssignedTo"]["displayName"] == "Pessoa QA"
    assert _wi(201)["System.State"] == "Liberada" and "System.AssignedTo" not in _wi(201)
    [comentario] = fake_ado.ESTADO["historico"]
    assert comentario.startswith("<div>Validado na web.</div><ul><li>CA001 &lt;ok&gt;</li>")
    assert f'href="http://127.0.0.1:{PORTA}/org/proj/_workitems/edit/200"' in comentario
    capsys.readouterr()
    assert cli.main(["fechar", "201", "--task", "104"]) == 0
    assert "nada a mudar" in capsys.readouterr().out


def test_fechar_task_que_falha_segura_a_pbi(cfg, monkeypatch):
    h = fechar.planejar(cfg, "201", 104)["hash"]
    original = AdoCliente.atualizar
    monkeypatch.setattr(AdoCliente, "atualizar", lambda s, wi, campos, rev: original(s, wi, campos, rev + 1))  # alguém mexeu
    linhas = fechar.aplicar(cfg, "201", h)
    assert len(linhas) == 1 and "DIVERGÊNCIA" in linhas[0] and "412" in linhas[0]
    assert _wi(104)["System.State"] == "A fazer" and _wi(201)["System.State"] == "Em teste"
    monkeypatch.undo()
    monkeypatch.chdir(cfg.raiz)
    # a Task fecha e a PBI falha: a segunda rodada só mexe na PBI e não repete o comentário
    monkeypatch.setattr(AdoCliente, "atualizar", lambda s, wi, campos, rev: original(s, wi, campos, rev + (wi == 201)))
    assert "DIVERGÊNCIA" in fechar.aplicar(cfg, "201", h)[1]
    monkeypatch.undo()
    plano = fechar.planejar(cfg, "201", 104)
    assert [bool(i["muda"] or i["comentar"]) for i in plano["itens"]] == [False, True]
    assert "OK pbi" in fechar.aplicar(cfg, "201", plano["hash"])[1] and len(fake_ado.ESTADO["historico"]) == 1


def test_fechar_estado_mudou_depois_da_aprovacao(cfg):
    h = fechar.planejar(cfg, "201", 104)["hash"]
    _wi(201)["System.State"] = "Liberada"
    with pytest.raises(ErroTrava, match="mudou desde a aprovação"):
        fechar.aplicar(cfg, "201", h)
    with pytest.raises(ErroTrava, match="não é o do último plano"):
        fechar.aplicar(cfg, "201", "0" * 12)
    assert not _gravou()


def test_fechar_bloqueios(cfg):
    def motivos(c=cfg, task=104):
        return " ".join(fechar.planejar(c, "201", task)["bloqueios"])
    assert "é 'Bug'" in motivos(task=102) and "não começa com '[QA]'" in motivos(task=103)
    assert "não tem evidência" in motivos(task=101)
    assert "não está ligada" in fechar.planejar(cfg, "201", 101)["avisos"][0]
    assert "'Pronta' não existe em Task. Existem: A fazer, Feita" in motivos(_mudar(cfg, "estado: Feita", "estado: Pronta"))
    (cfg.raiz / "testes/201/comentario.md").write_text("Rodei no harness", encoding="utf-8")
    assert "cita harness" in motivos()
    (cfg.raiz / "testes/201/comentario.md").unlink()
    assert "falta o comentário em testes/201/comentario.md" in motivos()
    with pytest.raises(ErroTrava, match="bloqueado"):
        fechar.aplicar(cfg, "201", fechar.planejar(cfg, "201", 104)["hash"])
    assert not _gravou()


@pytest.mark.parametrize("antes, depois, erro", [
    ("  fechar:\n", "  outra:\n", "defina ado.fechar"),
    ("responsavel:", "responsável:", "aceita só"),
])
def test_fechar_configuracao_errada(cfg, antes, depois, erro):
    with pytest.raises(ErroConfig, match=erro):
        fechar.planejar(_mudar(cfg, antes, depois), "201", 104)


def test_travas_do_cliente_valem_para_os_comandos_novos(cfg):
    from qa_engine import plano as pl
    c = pl.cliente(cfg, 201)
    with pytest.raises(ErroTrava, match="104 fora do plano"):
        c.atualizar(104, {"System.State": "Feita"}, 1)
    with pytest.raises(ErroTrava, match="200 fora do plano"):
        c.criar_item("Bug", {"System.Title": "x"}, [("System.LinkTypes.Related", 200)])
    with pytest.raises(ErroTrava, match="104 fora do plano"):
        c.ligados(104)
    assert not fake_ado.ESTADO["metodos"]


# ---------- nenhum valor de projeto no código ----------

URLS_PUBLICAS = {"https://dev.azure.com", "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"}
CHAVES_DE_PROJETO = {"organizacao", "projeto", "plano_id", "estado", "responsavel", "suites", "base_url"}


def valores_fixos(codigo: str) -> list[str]:
    """URL, valor padrão de chave de projeto, comparação com estado e lista de perfis escritos no código."""
    arvore, achados = ast.parse(codigo), []
    docs = {id(n.value) for n in ast.walk(arvore) if isinstance(n, ast.Expr)}  # docstring é exemplo, não valor
    for n in ast.walk(arvore):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
            if re.match(r"https?://\w", n.value) and n.value not in URLS_PUBLICAS:
                achados.append(f"{n.lineno}: URL {n.value}")
        if isinstance(n, ast.Call) and getattr(n.func, "attr", "") in ("get", "setdefault") and len(n.args) == 2:
            chave, padrao = (a.value if isinstance(a, ast.Constant) else None for a in n.args)
            if chave in CHAVES_DE_PROJETO and padrao:
                achados.append(f"{n.lineno}: {chave} = {padrao!r}")
        if isinstance(n, ast.Compare) and "System.State" in ast.dump(n):
            achados += [f"{n.lineno}: estado {c.value!r}" for c in n.comparators if isinstance(c, ast.Constant) and c.value]
        if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) in ("perfil", "Perfil"):
            fixos = [*n.args, *(k.value for k in n.keywords if k.arg == "nome")]
            achados += [f"{n.lineno}: perfil {a.value!r}" for a in fixos if isinstance(a, ast.Constant)]
    return achados


def test_o_verificador_acha_valor_fixo():
    codigo = """x = ado.get("organizacao", "acme"); y = f["System.State"] == "Pronta"; z = "https://acme.example"; w = cfg.perfil("aluno")
p = tp.get("plano_id", 12)"""
    assert len(valores_fixos(codigo)) == 5


def test_motor_sem_valor_fixo_de_projeto():
    achados = [f"{p.name}:{a}" for p in sorted(MOTOR.glob("*.py")) for a in valores_fixos(p.read_text(encoding="utf-8"))]
    assert achados == []
