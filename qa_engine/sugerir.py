"""qa sugerir <pbi>: para cada "elemento não encontrado", o que mudou na tela segundo os mapas do qa explorar.
Sem IA. Só mostra: nunca troca o locator nem roda o teste de novo, porque um botão com nome errado é bug."""
from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from pathlib import Path

from .analise import categorizar
from .config import Config
from .relatorio import Caso, Resumo

CATEGORIA = "elemento não encontrado"
MINIMO = 0.5  # abaixo disso não é parecido o bastante para mostrar
# atributo -> (peso, nome na tela). O test id existe para identificar, vale mais; seção e texto vizinho desempatam
PESOS = {"testid": (6, "test id"), "nome": (4, "nome"), "papel": (2, "papel"), "secao": (1, "seção"), "vizinho": (1, "texto vizinho")}
_LOCATOR = re.compile(r"(?:Locator:|waiting for)\s+((?:page\.)?(?:getBy|locator\().*)")
_TEXTO = r"""(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)"|/((?:[^/\\]|\\.)*)/\w*)"""


def locator_do_erro(erro: str) -> str:
    m = _LOCATOR.search(erro or "")
    return re.sub(r"\s+to be \w+$", "", m.group(1).strip()) if m else ""


def _normal(locator: str) -> str:
    return re.sub(r",\s*exact:\s*(true|false)|^page\.|\s", "", locator or "").replace('"', "'")


def perfil_do_locator(locator: str) -> dict:
    """O que dá para saber do elemento só pelo texto do último getBy do locator."""
    achados = re.findall(r"getBy(\w+)\(\s*" + _TEXTO + r"(?:\s*,\s*\{[^}]*?name:\s*" + _TEXTO + ")?", locator)
    if not achados:
        return {}
    tipo, *partes = achados[-1]
    valor, nome = next(filter(None, partes[:3]), ""), next(filter(None, partes[3:]), "")
    if tipo == "Role":
        return {k: v for k, v in (("papel", valor), ("nome", nome)) if v}
    return {"testid" if tipo == "TestId" else "nome": valor}


def _e_o_mesmo(e: dict, locator: str, perfil: dict) -> bool:
    if _normal(e.get("locator", "")) == _normal(locator):
        return True
    # só o papel (getByRole sem nome) não identifica ninguém
    return bool(perfil.keys() - {"papel"}) and all(e.get(k) == v for k, v in perfil.items())


def _identidade(e: dict) -> tuple:
    return tuple(e.get(k) or "" for k in ("testid", "papel", "nome", "secao"))


def semelhanca(antigo: dict, novo: dict) -> float:
    pontos = total = 0.0
    for campo, (peso, _) in PESOS.items():
        a, b = (str(x.get(campo) or "").lower() for x in (antigo, novo))
        if a:
            total += peso
            pontos += peso * (a == b if campo in ("papel", "secao") else SequenceMatcher(None, a, b, autojunk=False).ratio())
    return pontos / total if total else 0.0


def candidatos(antigo: dict, elementos: list[dict], ja_existiam: list[dict]) -> list[tuple[dict, list[str]]]:
    """Até 3 elementos parecidos, com o que mudou. Quem já estava no mapa antigo é outro elemento, não este renomeado."""
    fora = {_identidade(e) for e in ja_existiam}
    notas = [(semelhanca(antigo, e), e) for e in elementos if _identidade(e) not in fora]
    notas = sorted((n for n in notas if n[0] >= MINIMO), key=lambda n: -n[0])[:3]
    return [(e, [f"{rotulo}: \"{antigo[c]}\" → \"{e.get(c) or ''}\"" for c, (_, rotulo) in PESOS.items()
                 if c != "vizinho" and antigo.get(c) and antigo[c] != e.get(c)]) for _, e in notas]


def ler_mapas(cfg: Config, perfil: str) -> dict[str, list[tuple[str, list[dict]]]]:
    """tela -> [(execução, elementos)], da mais antiga para a mais nova. Mapa com falha simulada fica fora."""
    raiz = cfg.raiz / str((cfg.explorar or {}).get("pasta", "mapa"))
    telas: dict[str, list[tuple[str, list[dict]]]] = {}
    for arq in sorted(raiz.glob(f"*/*/{perfil}/mapa.json")):
        execucao, tela = arq.parent.parent, arq.parent.parent.parent.name
        if tela.endswith("-simulado"):
            continue
        try:
            elementos = json.loads(arq.read_text(encoding="utf-8"))["elementos"]
        except (OSError, ValueError, KeyError):
            continue
        telas.setdefault(tela, []).append((execucao.name, elementos))
    return telas


def _linhas_candidatos(lista: list[tuple[dict, list[str]]]) -> list[str]:
    return [f"    candidato: {e.get('locator')}" + (f" ({'; '.join(mudou)})" if mudou else "") for e, mudou in lista]


def explicar(locator: str, telas: dict[str, list[tuple[str, list[dict]]]], execucao: str) -> list[str]:
    """execucao: nome da pasta da execução que falhou (AAAAMMDD-HHMMSS, como a do mapa)."""
    perfil = perfil_do_locator(locator)
    for tela, mapas in telas.items():
        onde = next(((i, e) for i in range(len(mapas) - 1, -1, -1) for e in mapas[i][1] if _e_o_mesmo(e, locator, perfil)), None)
        if not onde:
            continue
        i, antigo = onde
        data, atuais = mapas[-1]
        if i == len(mapas) - 1:
            if data < execucao:
                return [f"    o último mapa de {tela} é de antes da falha: rode qa explorar {tela} e de novo qa sugerir"]
            return [f"    continua no mapa de {tela} ({data}): o locator está certo; confira estado, espera ou visibilidade"]
        achados = candidatos(antigo, atuais, mapas[i][1])
        return _linhas_candidatos(achados) or [f"    elemento sumiu da tela {tela}: pode ser bug"]
    achados = candidatos(perfil, [e for mapas in telas.values() for e in mapas[-1][1]], []) if perfil else []
    return ["    nunca apareceu num mapa" + ("; parecidos hoje:" if achados else ": mapeie a tela com qa explorar"), *_linhas_candidatos(achados)]


def falhas_de_elemento(resumo: Resumo) -> list[Caso]:
    return [c for c in resumo.falhas if categorizar(c.erro_texto or c.erro) == CATEGORIA]


def sugerir(cfg: Config, resumo: Resumo, pasta: Path) -> list[str]:
    linhas, vistos = [], set()
    for c in falhas_de_elemento(resumo):
        locator = locator_do_erro(c.erro_texto or c.erro)
        if (c.perfil, locator) in vistos:
            continue
        vistos.add((c.perfil, locator))
        linhas.append(f"  [{c.perfil}] {c.titulo[-70:]}: {locator or 'sem locator na mensagem'}")
        if locator:
            linhas += explicar(locator, ler_mapas(cfg, c.perfil), pasta.name)
        elif "strict mode violation" in c.erro_texto:
            linhas.append("    há mais de um igual na tela: filtre pela seção")
    return linhas
