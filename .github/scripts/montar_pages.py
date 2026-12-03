"""Monta a pasta publicar/ do GitHub Pages: índice, resumo e evidências de cada projeto e o histórico acumulado."""
import html
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

destino = Path(sys.argv[1])
projetos = [Path(p) for p in sys.argv[2:]]
destino.mkdir(parents=True, exist_ok=True)
itens = []
for proj in projetos:
    saida = proj / "saida"
    nome = proj.name
    alvo = destino / nome
    alvo.mkdir(parents=True, exist_ok=True)
    for f in ["resumo.html", "resumo.md"]:
        if (saida / f).exists():
            shutil.copy2(saida / f, alvo / f)
    for pbi in sorted(p for p in saida.iterdir() if p.is_dir() and not p.name.startswith("_")) if saida.exists() else []:
        if (pbi / "historico.jsonl").exists():
            (destino / "historico" / nome).mkdir(parents=True, exist_ok=True)
            shutil.copy2(pbi / "historico.jsonl", destino / "historico" / nome / f"{pbi.name}.jsonl")
        if (pbi / "evidencias").exists():
            shutil.copytree(pbi / "evidencias", alvo / pbi.name / "evidencias", dirs_exist_ok=True)
        ultima = (pbi / "ultima.txt").read_text().strip() if (pbi / "ultima.txt").exists() else ""
        for rel in (pbi / ultima).glob("*/html") if ultima else []:
            shutil.copytree(rel, alvo / pbi.name / "relatorio" / rel.parent.name, dirs_exist_ok=True)
    resumo = (saida / "resumo.md").read_text(encoding="utf-8").splitlines()[0][2:] if (saida / "resumo.md").exists() else "sem execução"
    itens.append(f'<li><a href="{html.escape(nome)}/resumo.html">{html.escape(nome)}</a>: {html.escape(resumo)}</li>')
(destino / "index.html").write_text(
    "<!doctype html><html lang='pt-BR'><meta charset='utf-8'><title>qa-engine: rotina diária</title>"
    "<style>body{font-family:system-ui,sans-serif;max-width:860px;margin:32px auto;padding:0 16px;line-height:1.5}</style>"
    "<h1>qa-engine: rotina diária de E2E</h1>"
    f"<p>Última execução: {datetime.now(timezone.utc):%d/%m/%Y %H:%M} UTC. Projetos de demonstração, sem dado real.</p>"
    f"<ul>{''.join(itens)}</ul>"
    "<p><a href='https://github.com/M-Gatti/qa-engine'>código no GitHub</a></p></html>", encoding="utf-8")
print(f"publicar/: {len(projetos)} projeto(s)")
