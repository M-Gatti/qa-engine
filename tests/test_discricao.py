"""O que vai para o cliente (Task, PDF, Test Run) não cita a ferramenta."""
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1] / "qa_engine"


def test_saidas_do_cliente_sem_nome_da_ferramenta():
    for nome in ("plano.py", "evidencias.py", "registrar.py", "bug.py", "fechar.py", "modelos/qa.config.exemplo.yaml"):
        texto = (RAIZ / nome).read_text(encoding="utf-8")
        assert "Gerado por qa-engine" not in texto, nome
        assert "Execução automatizada" not in texto, nome
