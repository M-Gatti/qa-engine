"""Ponta a ponta no site de demonstração: setup -> login -> rodar -> plano -> aplicar (ADO falso).
Precisa de Node e de um navegador do Playwright; pula se não houver. Lento (~1 min)."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

RAIZ_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ_REPO / "demo"))
import fake_ado  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("npx") is None or os.environ.get("QA_PULAR_E2E") == "1",
                                reason="sem Node ou QA_PULAR_E2E=1")


class Silencioso(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def qa(projeto: Path, *args: str) -> tuple[int, str]:
    r = subprocess.run([sys.executable, "-m", "qa_engine.cli", *args], cwd=projeto, capture_output=True,
                       text=True, encoding="utf-8", timeout=600)
    return r.returncode, r.stdout + r.stderr


def test_ponta_a_ponta(tmp_path):
    site = ThreadingHTTPServer(("127.0.0.1", 8765), partial(Silencioso, directory=str(RAIZ_REPO / "demo/site")))
    threading.Thread(target=site.serve_forever, daemon=True).start()
    ado = fake_ado.iniciar(8766)
    fake_ado.resetar()
    try:
        projeto = tmp_path / "demo"
        shutil.copytree(RAIZ_REPO / "demo/projeto", projeto)
        shutil.copy(projeto / "env.demo", projeto / ".env")

        cod, out = qa(projeto, "setup")
        assert cod == 0, out
        assert len(out.splitlines()) <= 15

        cod, out = qa(projeto, "login")
        assert cod == 0 and out.count("login feito") == 2, out
        cod, out = qa(projeto, "login")
        assert out.count("sessão válida") == 2, out

        (projeto / "evidencias-manuais/DEMO-1").mkdir(parents=True)
        (projeto / "evidencias-manuais/DEMO-1/ios-appLive.mp4").write_bytes(b"manual")
        cod, out = qa(projeto, "rodar", "DEMO-1")
        assert cod == 0, out
        assert "APROVADO | 5/5" in out  # aluno sem CT-03 (perfis.yaml)
        evid = sorted(p.name for p in (projeto / "saida/DEMO-1/evidencias").iterdir() if not p.name.startswith((".", "_")))
        assert len(evid) == 4 and "ios-appLive.mp4" in evid
        assert any(re.fullmatch(r"DEMO-1_web_aluno_\d{8}-\d{4}\.webm", n) for n in evid)
        assert any(re.fullmatch(r"DEMO-1_resumo_\d{8}-\d{4}\.pdf", n) for n in evid)
        # 0.6.6: o PDF traz o print do estado final de cada caso (a fixture tira ao terminar)
        pdf = next(p for p in (projeto / "saida/DEMO-1/evidencias").iterdir() if p.suffix == ".pdf")
        assert b"/Subtype /Image" in pdf.read_bytes()

        assert (projeto / "saida/DEMO-1/historico.jsonl").read_text(encoding="utf-8").count("\n") == 5
        cod, out = qa(projeto, "resumo")
        assert cod == 0 and "5 testes, 5 passaram" in out, out
        cod, out = qa(projeto, "plano", "DEMO-1", "--task", "101")
        assert cod == 0, out
        h = re.search(r"hash: ([0-9a-f]{12})", out).group(1)
        cod, out = qa(projeto, "aplicar", "DEMO-1", "--hash", h)
        assert cod == 0 and out.count(" OK ") == 4, out
        assert len(fake_ado.ESTADO["wi"][101]["relations"]) == 4

        # regressão (0042): promove o que passou, roda de novo sem mexer na última execução da PBI
        cod, out = qa(projeto, "promover", "DEMO-1")
        assert cod == 0 and "aluno: CT-01, CT-02" in out and "docente: CT-01, CT-02, CT-03" in out, out
        ultima = (projeto / "saida/DEMO-1/ultima.txt").read_text()
        cod, out = qa(projeto, "regressao")
        assert cod == 0 and "APROVADA | 5/5 passaram" in out, out
        assert (projeto / "saida/DEMO-1/ultima.txt").read_text() == ultima

        # login Microsoft genérico numa tela fictícia
        cod, out = qa(projeto, "executar", "MS-1", "--perfil", "aluno")
        assert cod == 0 and "APROVADO | 1/1" in out, out

        # um teste quebrado: código 1, resumo com a falha, evidência marcada REPROVADO
        spec = projeto / "testes/DEMO-1/DEMO-1.spec.ts"
        spec.write_text(spec.read_text(encoding="utf-8").replace("Aula de Cálculo I", "Aula que não existe"),
                        encoding="utf-8")
        cod, out = qa(projeto, "rodar", "DEMO-1", "--mesmo-reprovado")
        assert cod == 1, out
        assert "REPROVADO" in out and "x [aluno]" in out and "CT-02" in out
        assert any("_REPROVADO" in p.name for p in (projeto / "saida/DEMO-1/evidencias").iterdir())
        assert "(elemento não encontrado)" in out, out
        cod, out = qa(projeto, "regressao")
        assert cod == 1 and "2 falharam (2 nova(s))" in out and "NOVA DEMO-1 CT-02 [aluno]" in out, out
        cod, out = qa(projeto, "limpar", "DEMO-1", "--task", "101")
        assert cod == 0 and "1 pasta(s) de execução" in out, out  # a 1ª execução (anexada) sai; a última fica
        h = re.search(r"hash: ([0-9a-f]{12})", out).group(1)
        cod, out = qa(projeto, "limpar", "DEMO-1", "--hash", h)
        assert cod == 0 and "apagado" in out, out
    finally:
        site.shutdown()
        ado.shutdown()
