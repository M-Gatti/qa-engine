"""Spec 0055, parte C: da pasta vazia à regressão, só com o qa e os arquivos de demo/do-zero.

Precisa da loja de treino no ar. No CI (job do-zero) o QA_LOJA vem preenchido, e loja fora do ar é falha, não pulo:
    docker run -d -p 3000:3000 bkimminich/juice-shop:v20.5.0
    QA_LOJA=http://127.0.0.1:3000 python -m pytest tests/test_do_zero.py -s
QA_BIN aponta para outro qa (no CI, o do wheel instalado num ambiente limpo)."""
from __future__ import annotations

import http.client
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[1] / "demo"
sys.path.insert(0, str(DEMO))
import fake_ado  # noqa: E402
import loja_com_defeito  # noqa: E402

LOJA = os.environ.get("QA_LOJA", "")
QA = [os.environ["QA_BIN"]] if os.environ.get("QA_BIN") else [sys.executable, "-m", "qa_engine.cli"]
PORTA_LOJA, PORTA_ADO = 3001, 8767  # as mesmas do env.demo e do qa.config.yaml
FILHO = "System.LinkTypes.Hierarchy-Forward"


def _pbi_no_azure() -> dict:
    fake_ado.resetar()
    wi = fake_ado.ESTADO["wi"]
    wi[300] = {"id": 300, "rev": 1, "relations": [{"rel": FILHO, "url": "http://x/_apis/wit/workItems/301"}], "fields": {
        "System.WorkItemType": "Product Backlog Item", "System.Title": "Compra na loja", "System.State": "Em teste",
        "System.AreaPath": "Loja", "System.IterationPath": "Loja\\Sprint 1", "System.AssignedTo": {"displayName": "Pessoa QA"},
        "System.Description": "<div>Como cliente, quero achar um produto e pôr na cesta</div>",
        "Microsoft.VSTS.Common.AcceptanceCriteria": "<ul><li>CA001 menu da conta com o e-mail</li><li>CA002 cesta com a quantidade "
        "adicionada</li><li>CA003 busca por nome</li><li>CA004 administração só para administrador</li></ul>"}}
    wi[301] = {"id": 301, "rev": 1, "relations": [], "fields": {
        "System.WorkItemType": "Task", "System.Title": "[QA] Testar 300", "System.State": "A fazer"}}
    return wi


@pytest.mark.skipif(not LOJA, reason="sem QA_LOJA (roda no job do-zero)")
def test_da_pasta_vazia_a_regressao(tmp_path):
    projeto = tmp_path / "projeto"
    projeto.mkdir()

    def qa(*args: str, codigo: int = 0) -> str:
        r = subprocess.run([*QA, *args], cwd=projeto, capture_output=True, text=True, encoding="utf-8", timeout=900)
        saida = r.stdout + r.stderr
        print(f"\n$ qa {' '.join(args)}\n{saida}")
        assert r.returncode == codigo, saida
        return saida

    def gravar(*args: str) -> str:
        """Mostra o plano e aprova com o hash dele, como a pessoa faz."""
        h = re.search(r"(?:hash:|--hash) ([0-9a-f]{12})", qa(*args)).group(1)
        return qa("aplicar" if args[0] == "plano" else args[0], args[1], "--hash", h)

    loja, ado, wi = loja_com_defeito.iniciar(LOJA, PORTA_LOJA), fake_ado.iniciar(PORTA_ADO), _pbi_no_azure()
    try:
        # pasta vazia: o setup cria os modelos e diz o que falta; depois entram só os arquivos do projeto
        assert "FALTA" in qa("setup", codigo=1)
        shutil.copytree(DEMO / "do-zero", projeto, dirs_exist_ok=True, ignore=shutil.ignore_patterns("testes"))
        (projeto / "env.demo").rename(projeto / ".env")
        assert "Pronto." in qa("setup")

        qa("baixar", "300")
        assert "CA002 cesta com a quantidade" in (projeto / "pbis/300.md").read_text(encoding="utf-8")
        qa("novo", "300", "--perfis", "cliente,administrador")
        shutil.copytree(DEMO / "do-zero/testes", projeto / "testes", dirs_exist_ok=True)  # o que a pessoa escreve

        # testar e evidência
        assert qa("login").count("login feito") == 2
        assert "APROVADO | 7/7" in qa("rodar", "300")
        gravar("plano", "300", "--task", "301")
        anexos = {r["attributes"]["name"].rsplit("_", 1)[0] for r in wi[301]["relations"]}
        assert anexos == {"300_web_cliente", "300_web_administrador", "300_resumo"}

        # Test Plans: os casos entram na suíte e recebem o resultado
        gravar("casos", "300")
        assert len(fake_ado.ESTADO["suites"][11]) == 5
        gravar("registrar", "300")
        run, = fake_ado.ESTADO["runs"].values()
        assert [r["outcome"] for r in run["results"]] == ["Passed"] * 5 and run["state"] == "Completed"

        gravar("fechar", "300", "--task", "301")
        assert (wi[301]["fields"]["System.State"], wi[300]["fields"]["System.State"]) == ("Feita", "Liberada")

        qa("promover", "300")
        assert "APROVADA | 7/7 passaram" in qa("regressao")

        # defeito plantado na loja: a regressão acusa só o caso da cesta, e ele vira bug
        loja.defeitos.add("quantidade-da-cesta")
        saida = qa("regressao", codigo=1)
        assert "6/7 passaram, 1 falharam (1 nova(s))" in saida and "NOVA 300 CT-02 [cliente]" in saida
        assert "x [cliente]" in qa("rodar", "300", "--perfil", "cliente", "--mesmo-reprovado", codigo=1)
        gravar("bug", "bugs/quantidade.yaml")
        bug, = [w for w in wi.values() if w["fields"].get("System.Title", "").startswith("[TREINO] Cesta mostra")]
        assert any(r.get("attributes", {}).get("name", "").endswith("_REPROVADO.pdf") for r in bug["relations"])

        loja.defeitos.clear()
        assert "APROVADA | 7/7 passaram" in qa("regressao")
        proprios = [p for p in projeto.rglob("*.py") if "node_modules" not in p.parts]
        assert not proprios, "o projeto não pode precisar de script"
    finally:
        loja.shutdown()
        ado.shutdown()


def test_defeito_so_muda_a_resposta_dele():
    """Sem a loja: o Azure falso serve de destino para conferir que o resto passa sem mudança."""
    corpo = {"data": {"Products": [{"name": "a", "BasketItem": {"quantity": 1}}]}}
    _, caminho, mudar = loja_com_defeito.DEFEITOS["quantidade-da-cesta"]
    mudar(corpo)
    assert corpo["data"]["Products"][0] == {"name": "a", "BasketItem": {"quantity": 2}}
    assert re.fullmatch(caminho, "/rest/basket/3") and not re.fullmatch(caminho, "/rest/basket/3/checkout")
    ado, proxy = fake_ado.iniciar(8796), loja_com_defeito.iniciar("http://127.0.0.1:8796", 8797)
    try:
        fake_ado.resetar()
        proxy.defeitos.add("quantidade-da-cesta")
        con = http.client.HTTPConnection("127.0.0.1", 8797)
        con.request("GET", "/org/proj/_apis/wit/workitems/101", headers={"Authorization": "Basic x"})
        resp = con.getresponse()
        assert resp.status == 200 and b'"id": 101' in resp.read()
    finally:
        proxy.shutdown()
        ado.shutdown()
