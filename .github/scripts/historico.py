"""Histórico da rotina diária guardado na branch `dados` (spec 0020). Só biblioteca padrão.

A rotina não depende mais do GitHub Pages para lembrar o passado: antes de rodar, o histórico
vem da branch `dados`; depois de rodar, volta para lá num commit da própria Action.

Uso:
  python historico.py trazer  <pasta_dados> <pasta_projeto>:<pbi> [...]
  python historico.py guardar <pasta_dados> <pasta_projeto>:<pbi> [...] [--dias 90]

Layout na branch `dados`:
  historico/<projeto>/<pbi>.jsonl          linhas dos últimos N dias (uma por teste e execução)
  historico/<projeto>/<pbi>.semanas.jsonl  o que ficou mais velho, resumido por semana
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


def ler(arq: Path) -> list[dict]:
    itens = []
    if arq.exists():
        for linha in arq.read_text(encoding="utf-8").splitlines():
            try:
                itens.append(json.loads(linha))
            except json.JSONDecodeError:
                pass  # linha corrompida não derruba a rotina
    return itens


def escrever(arq: Path, itens: list[dict]) -> None:
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text("".join(json.dumps(i, ensure_ascii=False, sort_keys=True) + "\n" for i in itens), encoding="utf-8")


def _semana(dia: str) -> str:
    a, s, _ = date.fromisoformat(dia[:10]).isocalendar()
    return f"{a}-S{s:02d}"


def reter(itens: list[dict], semanas: list[dict], hoje: date, dias: int = 90) -> tuple[list[dict], list[dict]]:
    """Separa o que fica linha a linha (últimos `dias`) do que vira resumo semanal.

    Junta com o resumo semanal que já existia, sem contar duas vezes a mesma semana.
    A soma de testes (recentes + resumos) nunca muda.
    """
    corte = (hoje - timedelta(days=dias - 1)).isoformat()
    recentes = [i for i in itens if i.get("data", "")[:10] >= corte]
    velhos = [i for i in itens if i.get("data", "")[:10] < corte]
    por_semana: dict[str, dict] = {s["semana"]: dict(s) for s in semanas}
    novas: dict[str, dict] = defaultdict(lambda: {"total": 0, "passou": 0, "falhou": 0, "instavel": 0, "pulado": 0,
                                                  "execucoes": set()})
    for i in velhos:
        sem = _semana(i["data"])
        n = novas[sem]
        n["total"] += 1
        status = i.get("status", "falhou")
        n[status if status in ("passou", "falhou", "instavel", "pulado") else "falhou"] += 1
        n["execucoes"].add(i.get("execucao", ""))
    for sem, n in novas.items():
        atual = por_semana.get(sem, {"semana": sem, "total": 0, "passou": 0, "falhou": 0, "instavel": 0,
                                     "pulado": 0, "execucoes": 0})
        for k in ("total", "passou", "falhou", "instavel", "pulado"):
            atual[k] += n[k]
        atual["execucoes"] += len(n["execucoes"])
        por_semana[sem] = atual
    return recentes, [por_semana[k] for k in sorted(por_semana)]


def _pares(args: list[str]) -> list[tuple[Path, str]]:
    pares = []
    for a in args:
        pasta, _, pbi = a.rpartition(":")
        if not pasta or not pbi:
            raise SystemExit(f"argumento inválido (use pasta:pbi): {a}")
        pares.append((Path(pasta), pbi))
    return pares


def trazer(dados: Path, pares: list[tuple[Path, str]]) -> int:
    for proj, pbi in pares:
        origem = dados / "historico" / proj.name / f"{pbi}.jsonl"
        destino = proj / "saida" / pbi / "historico.jsonl"
        destino.parent.mkdir(parents=True, exist_ok=True)
        itens = ler(origem)
        if itens:
            escrever(destino, itens)
        print(f"{proj.name}/{pbi}: {len(itens)} linhas trazidas da branch dados")
    return 0


def guardar(dados: Path, pares: list[tuple[Path, str]], dias: int, hoje: date | None = None) -> int:
    hoje = hoje or datetime.now(timezone.utc).date()
    for proj, pbi in pares:
        itens = ler(proj / "saida" / pbi / "historico.jsonl")
        base = dados / "historico" / proj.name
        recentes, semanas = reter(itens, ler(base / f"{pbi}.semanas.jsonl"), hoje, dias)
        escrever(base / f"{pbi}.jsonl", recentes)
        if semanas:
            escrever(base / f"{pbi}.semanas.jsonl", semanas)
        print(f"{proj.name}/{pbi}: {len(recentes)} linhas recentes, {len(semanas)} semanas resumidas")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) < 3 or argv[0] not in ("trazer", "guardar"):
        print(__doc__)
        return 2
    dias = 90
    if "--dias" in argv:
        k = argv.index("--dias")
        dias = int(argv[k + 1])
        argv = argv[:k] + argv[k + 2:]
    dados, pares = Path(argv[1]), _pares(argv[2:])
    return trazer(dados, pares) if argv[0] == "trazer" else guardar(dados, pares, dias)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
