"""qa sugerir e "não conferido" (spec 0050): comparação de mapas, sem navegador, e uma rodada na demo com a tela mudada."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

from qa_engine import relatorio as rl
from qa_engine import sugerir as sg
from qa_engine.config import Config, Perfil

NAO_ACHOU = "Error: expect(locator).toBeVisible() failed\n\nLocator: {}\nExpected: visible\nError: element(s) not found"


def el(nome, papel="button", testid="", secao="Notas", vizinho="Fechar o bimestre", **extra):
    loc = f"page.getByTestId('{testid}')" if testid else f"page.getByRole('{papel}', {{ name: '{nome}', exact: true }})"
    return {"nome": nome, "papel": papel, "testid": testid, "secao": secao, "vizinho": vizinho, "locator": loc, **extra}


@pytest.fixture
def mapear(tmp_path):
    cfg = Config(raiz=tmp_path, projeto="p", base_url="https://a.test", perfis=[Perfil("aluno")], explorar={})

    def gravar(execucao, elementos, tela="notas"):
        pasta = tmp_path / "mapa" / tela / execucao / "aluno"
        pasta.mkdir(parents=True)
        (pasta / "mapa.json").write_text(json.dumps({"elementos": elementos}), encoding="utf-8")
    return cfg, gravar


def rodar(cfg, locator, execucao="20261226-100000"):
    caso = rl.Caso("CT-01 Salva", "aluno", "falhou", 1, "", "Error", NAO_ACHOU.format(locator))
    return "\n".join(sg.sugerir(cfg, rl.Resumo([caso], 1), Path(execucao)))


SALVAR = "getByRole('button', { name: 'Salvar notas' })"


def test_nome_mudou_vira_candidato_com_o_que_mudou(mapear):
    cfg, gravar = mapear
    gravar("20261220-100000", [el("Salvar notas"), el("Ajuda", "link", vizinho="Rodapé")])
    gravar("20261226-110000", [el("Gravar notas"), el("Ajuda", "link", vizinho="Rodapé"), el("Sair", "link", secao="Topo", vizinho="")])
    saida = rodar(cfg, SALVAR)
    assert saida.count("candidato:") == 1
    assert "name: 'Gravar notas'" in saida and 'nome: "Salvar notas" → "Gravar notas"' in saida


def test_botao_removido_e_bug_e_nao_sugere_o_vizinho_que_ja_existia(mapear):
    cfg, gravar = mapear
    gravar("20261220-100000", [el("Salvar notas"), el("Salvar rascunho")])
    gravar("20261226-110000", [el("Salvar rascunho")])
    saida = rodar(cfg, SALVAR)
    assert "sumiu da tela notas: pode ser bug" in saida and "candidato" not in saida


def test_dois_parecidos_saem_os_dois_com_o_melhor_primeiro(mapear):
    cfg, gravar = mapear
    gravar("20261220-100000", [el("Salvar notas")])
    gravar("20261226-110000", [el("Enviar notas"), el("Salvar nota"), *[el(f"Item {i}", "link", secao="Menu", vizinho="") for i in range(5)]])
    cands = re.findall(r"candidato: .*?name: '([^']+)'", rodar(cfg, SALVAR))
    assert cands == ["Salvar nota", "Enviar notas"]


def test_test_id_mantido_reconhece_mesmo_com_texto_e_papel_novos(mapear):
    cfg, gravar = mapear
    gravar("20261220-100000", [el("Salvar notas", testid="btn-salvar")])
    gravar("20261226-110000", [el("Concluir", "link", testid="btn-salvar-notas")])
    saida = rodar(cfg, "getByTestId('btn-salvar')")
    assert 'test id: "btn-salvar" → "btn-salvar-notas"' in saida and 'papel: "button" → "link"' in saida


def test_continua_na_tela_ou_mapa_velho(mapear):
    cfg, gravar = mapear
    gravar("20261226-110000", [el("Salvar notas")])
    assert "continua no mapa de notas" in rodar(cfg, SALVAR)
    assert "é de antes da falha: rode qa explorar notas" in rodar(cfg, SALVAR, "20261227-100000")


def test_nunca_mapeado_nao_afirma_que_sumiu(mapear):
    cfg, gravar = mapear
    assert "mapeie a tela" in rodar(cfg, SALVAR)
    gravar("20261226-110000", [el("Salvar nota")])
    saida = rodar(cfg, SALVAR)
    assert "nunca apareceu num mapa; parecidos hoje" in saida and "sumiu" not in saida


def test_mapa_simulado_e_mapa_quebrado_nao_contam(mapear):
    cfg, gravar = mapear
    gravar("20261226-110000", [el("Salvar notas")], tela="notas-simulado")
    (cfg.raiz / "mapa" / "notas" / "20261226-110000" / "aluno").mkdir(parents=True)
    (cfg.raiz / "mapa" / "notas" / "20261226-110000" / "aluno" / "mapa.json").write_text("{", encoding="utf-8")
    assert "mapeie a tela" in rodar(cfg, SALVAR)


@pytest.mark.parametrize("locator,perfil", [
    ("page.getByRole('button', { name: 'Salvar', exact: true })", {"papel": "button", "nome": "Salvar"}),
    ("getByRole('button', { exact: true, name: /salvar/i })", {"papel": "button", "nome": "salvar"}),
    ("locator('#x').getByText(\"Olá\")", {"nome": "Olá"}),
    ("getByTestId('a-b')", {"testid": "a-b"}), ("locator('#email')", {}),
])
def test_perfil_do_locator(locator, perfil):
    assert sg.perfil_do_locator(locator) == perfil


def test_so_falha_de_elemento_entra():
    caso = rl.Caso("CT-01", "aluno", "falhou", 1, "", "x", "Error: net::ERR_CONNECTION_REFUSED at https://a.test")
    assert sg.falhas_de_elemento(rl.Resumo([caso], 1)) == []


def test_nao_conferido():
    casos = [rl.Caso("CT-01 Entra", "aluno", "passou", 1, ""), rl.Caso("CT-02 Sai", "aluno", "pulado", 1, "")]
    linhas = rl.nao_conferido(rl.Resumo(casos, 1), {"CT-01", "CT-02", "CT-03", "CT-04"},
                              "test('CT-01 Entra') test('CT-02 Sai') test('CT-03 Volta')", ["aluno", "docente"])
    assert linhas == ["  não conferido:", "    casos sem teste (1): CT-04", "    casos com teste que não rodaram (2): CT-02, CT-03",
                      "    perfis não rodados (1): docente", "    pulados (1): [aluno] CT-02 Sai"]
    assert rl.nao_conferido(rl.Resumo(casos[:1], 1), {"CT-01"}, "CT-01", ["aluno"]) == []


def test_na_demo_com_a_tela_alterada(tmp_path):
    """Botão com nome novo vira candidato; botão removido vira aviso de bug; o arquivo de teste não muda."""
    import shutil
    from test_ponta_a_ponta import RAIZ_REPO, qa
    sys.path.insert(0, str(RAIZ_REPO / "demo"))
    import servidor_demo
    site = tmp_path / "site"
    shutil.copytree(RAIZ_REPO / "demo/site", site)
    projeto = tmp_path / "demo"
    shutil.copytree(RAIZ_REPO / "demo/projeto", projeto)
    env = (projeto / "env.demo").read_text(encoding="utf-8")
    (projeto / ".env").write_text(env.replace(":8765", ":8767"), encoding="utf-8")  # as outras demos seguram a 8765
    teste = projeto / "testes/DEMO-1/DEMO-1.spec.ts"
    teste.write_text("""import { test, expect } from '../../.qa/motor/fixtures';
for (const nome of ['Conhecer o portal', 'Buscar']) {
  test(`CT-01 ${nome}`, async ({ page }) => {
    await page.goto('/home.html');
    await expect(page.getByRole(nome === 'Buscar' ? 'searchbox' : 'button', { name: nome })).toBeVisible({ timeout: 3000 });
  });
}
""", encoding="utf-8")
    (teste.parent / "casos.md").write_text("- CT-01 Tela inicial\n- CT-09 Só manual\n", encoding="utf-8")
    antes = teste.read_text(encoding="utf-8")
    original, servidor_demo.SITE = servidor_demo.SITE, site
    servidor = servidor_demo.iniciar(8767)
    try:
        assert qa(projeto, "setup")[0] == 0
        assert qa(projeto, "explorar", "home", "--perfil", "aluno")[0] == 0
        home = site / "home.html"
        html = home.read_text(encoding="utf-8")
        novo = re.sub(r"<[^>]*type=.search.[^>]*>", "", html.replace("Conhecer o portal", "Conheça o portal"))
        assert novo != html and "search" not in re.sub(r"(?s)<style.*?</style>", "", novo)
        home.write_text(novo, encoding="utf-8")
        cod, out = qa(projeto, "executar", "DEMO-1", "--perfil", "aluno")
        assert cod == 1 and "qa sugerir DEMO-1" in out, out
        assert "casos sem teste (1): CT-09" in out and "perfis não rodados" in out, out
        assert "é de antes da falha" in qa(projeto, "sugerir", "DEMO-1")[1]
        assert qa(projeto, "explorar", "home", "--perfil", "aluno")[0] == 0
        cod, out = qa(projeto, "sugerir", "DEMO-1")
        assert cod == 0 and 'nome: "Conhecer o portal" → "Conheça o portal"' in out, out
        assert "sumiu da tela home: pode ser bug" in out, out
        assert teste.read_text(encoding="utf-8") == antes
    finally:
        servidor.shutdown()
        servidor_demo.SITE = original
