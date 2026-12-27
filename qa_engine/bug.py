"""qa bug <arquivo.yaml>: cria o bug no formato do time, com plano, hash e leitura de volta.

O arquivo tem pbi, titulo e uma chave por seção; opcionais: imagem, anexos, relacionadas e campos.
O formato vem de ado.bug no qa.config.yaml:

    bug:
      tipo: Bug
      titulo: "[{ambiente}] {titulo}"               # chaves do arquivo; padrão "{titulo}"
      campo_texto: Microsoft.VSTS.TCM.ReproSteps    # onde vai o texto
      secoes: {fluxo: Fluxo, imagem: Evidência, atual: Resultado atual, esperado: Resultado esperado}
      campos: {Microsoft.VSTS.Common.Priority: 2}   # valem para todo bug; o arquivo pode trocar
"""
from __future__ import annotations

import html
import json
from pathlib import Path

import yaml

from . import plano as pl
from .ado import FILHO_DE, RELACIONADO, AdoCliente, ErroApi, ErroTrava, anexos_existentes
from .config import Config, ErroConfig

FIXAS = {"pbi", "titulo", "imagem", "anexos", "relacionadas", "campos"}


def _formato(cfg: Config) -> dict:
    f = (cfg.ado or {}).get("bug") or {}
    if not f.get("secoes"):
        raise ErroConfig("defina ado.bug.secoes no qa.config.yaml (chave do arquivo: título da seção)")
    return {"tipo": "Bug", "titulo": "{titulo}", "campo_texto": "Microsoft.VSTS.TCM.ReproSteps", **f}


def _ler(arquivo: Path) -> dict:
    if not arquivo.is_file():
        raise ErroConfig(f"não existe: {arquivo}")
    try:
        b = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ErroConfig(f"{arquivo.name} não é um YAML válido: {str(e)[:200]}") from None
    if not isinstance(b, dict) or not str(b.get("pbi", "")).isdigit():
        raise ErroConfig(f"{arquivo.name}: falta 'pbi' com o número da PBI")
    return b


def _titulo(formato: dict, b: dict) -> str:
    try:
        return str(formato["titulo"]).format(**b).strip()
    except (KeyError, IndexError, ValueError) as e:
        raise ErroConfig(f"ado.bug.titulo usa uma chave que o arquivo não tem: {e}") from None


def _texto(formato: dict, b: dict, url_imagem: str = "") -> str:
    partes = []
    for chave, rotulo in formato["secoes"].items():
        if chave == "imagem":
            valor = f'<br><img src="{html.escape(url_imagem)}" width="900">' if url_imagem else ""
        else:
            valor = html.escape(str(b.get(chave) or "").strip(), quote=False).replace("\n", "<br>")
        partes.append(f"<div><b>{html.escape(str(rotulo))}:</b> {valor}</div><div><br></div>")
    return "".join(partes)


def _registro(cfg: Config, b: dict, arquivo: Path) -> Path:
    return cfg.dir_pbi(str(b["pbi"])) / "bugs" / f"{arquivo.stem}.json"


def _arquivos(cfg: Config, b: dict, bloqueios: list[str]) -> list[dict]:
    """Imagem primeiro, depois os anexos. Aceita curinga, desde que ache um arquivo só."""
    limite, saida = float((cfg.ado or {}).get("limite_anexo_mb", 60)), []
    anexos = b.get("anexos") or []
    pedidos = [("imagem", b["imagem"])] if b.get("imagem") else []
    pedidos += [("anexo", a) for a in ([anexos] if isinstance(anexos, str) else anexos)]
    for papel, nome in pedidos:
        raiz = cfg.raiz.resolve()
        achados = [] if Path(str(nome)).is_absolute() else [
            p for p in cfg.raiz.glob(str(nome)) if p.is_file() and raiz in p.resolve().parents]
        if len(achados) != 1:
            bloqueios.append(f"{papel} '{nome}': {len(achados)} arquivo(s) no projeto, preciso de um")
            continue
        tam = achados[0].stat().st_size
        if tam > limite * 1048576:
            bloqueios.append(f"{achados[0].name} tem {tam / 1048576:.1f} MB (limite {limite:g} MB)")
        saida.append({"papel": papel, "caminho": pl.rel(cfg, achados[0]), "nome": achados[0].name, "bytes": tam,
                      "sha256": pl.sha256_arquivo(achados[0])})
    return saida


def montar(cfg: Config, arquivo: Path) -> tuple[dict, AdoCliente]:
    formato, b = _formato(cfg), _ler(arquivo)
    pbi, relacionadas = int(b["pbi"]), [int(x) for x in b.get("relacionadas") or []]
    titulo, bloqueios = _titulo(formato, b), []
    faltam = [k for k in formato["secoes"] if k != "imagem" and not str(b.get(k) or "").strip()]
    if faltam:
        bloqueios.append(f"seção vazia no arquivo: {', '.join(faltam)}")
    sobram = [k for k in b if k not in FIXAS and k not in formato["secoes"] and f"{{{k}}}" not in str(formato["titulo"])]
    if sobram:
        bloqueios.append(f"chave que não vai para o bug: {', '.join(map(str, sobram))}")
    if b.get("imagem") and "imagem" not in formato["secoes"]:
        bloqueios.append("o arquivo tem imagem, mas ado.bug.secoes não tem a seção 'imagem'")
    texto = _texto(formato, b)
    if citadas := pl.cita_ferramenta(cfg, f"{titulo} {texto}"):
        bloqueios.append(f"o texto cita {', '.join(citadas)} (ado.nao_citar)")
    arquivos = _arquivos(cfg, b, bloqueios)

    cli = pl.cliente(cfg, pbi, *relacionadas)
    campos_pbi = cli.work_item(pbi)["fields"]
    campos = {"System.Title": titulo, "System.AreaPath": campos_pbi.get("System.AreaPath"),
              "System.IterationPath": campos_pbi.get("System.IterationPath"), formato["campo_texto"]: texto,
              **(formato.get("campos") or {}), **(b.get("campos") or {})}
    relacoes = [[FILHO_DE, pbi]] + [[RELACIONADO, x] for x in relacionadas]
    existentes = [{"id": w["id"], "estado": w["fields"].get("System.State", ""), "titulo": w["fields"].get("System.Title", "")}
                  for w in cli.ligados(pbi) if w["fields"].get("System.WorkItemType") == formato["tipo"]]
    igual = [e["id"] for e in existentes if e["titulo"].strip().lower() == titulo.lower()]
    if igual:
        bloqueios.append(f"a PBI já tem o bug {igual[0]} com este título")
    if not bloqueios:
        try:
            cli.criar_item(formato["tipo"], campos, relacoes, so_validar=True)
        except ErroApi as e:
            bloqueios.append(f"o Azure recusou: {e}")
    plano = {"pbi": pbi, "tipo": formato["tipo"], "campos": campos, "relacoes": relacoes, "arquivos": arquivos}
    plano["hash"] = pl.hash_de(plano)
    plano.update(bloqueios=bloqueios, existentes=existentes, titulo_pbi=campos_pbi.get("System.Title", ""),
                 secoes={str(r): "(imagem)" if k == "imagem" else str(b.get(k) or "") for k, r in formato["secoes"].items()})
    return plano, cli


def _ja_criado(reg: Path) -> None:
    novo = json.loads(reg.read_text(encoding="utf-8")).get("id") if reg.exists() else None
    if novo:
        raise ErroTrava(f"este arquivo já virou o bug {novo}; para outro bug, use outro arquivo")


def planejar(cfg: Config, arquivo: Path) -> dict:
    reg = _registro(cfg, _ler(arquivo), arquivo)
    _ja_criado(reg)
    plano, _ = montar(cfg, arquivo)
    reg.parent.mkdir(parents=True, exist_ok=True)
    reg.write_text(json.dumps({"hash": plano["hash"]}), encoding="utf-8")
    return plano


def aplicar(cfg: Config, arquivo: Path, hash_aprovado: str) -> tuple[int, list[str]]:
    reg = _registro(cfg, _ler(arquivo), arquivo)
    _ja_criado(reg)
    pl.conferir_hash(reg, hash_aprovado, f"qa bug {arquivo}")
    plano, cli = montar(cfg, arquivo)
    if plano["hash"] != hash_aprovado:
        raise ErroTrava(f"o arquivo, a PBI ou um anexo mudou desde a aprovação. Rode qa bug {arquivo} de novo")
    if plano["bloqueios"]:
        raise ErroTrava("bug bloqueado: " + "; ".join(plano["bloqueios"]))

    enviados = [(a, cli.enviar_anexo(a["nome"], (cfg.raiz / a["caminho"]).read_bytes())) for a in plano["arquivos"]]
    imagem = next((url for a, url in enviados if a["papel"] == "imagem"), "")
    formato = _formato(cfg)
    campos = {**plano["campos"], formato["campo_texto"]: _texto(formato, _ler(arquivo), imagem)}
    novo = cli.criar_item(plano["tipo"], campos, [tuple(r) for r in plano["relacoes"]])
    reg.write_text(json.dumps({"hash": hash_aprovado, "id": novo}), encoding="utf-8")  # antes do anexo: se cair, não cria outro
    anexos = [(url, "Evidência") for a, url in enviados if a["papel"] == "anexo"]
    linhas = []
    if anexos:
        try:
            cli.ligar_anexos(novo, anexos, "")
        except ErroApi as e:
            linhas.append(f"  aviso: {e}")
    lido = cli.work_item(novo)  # leitura de volta
    tem = anexos_existentes(lido)
    ok = lido["fields"].get("System.Title") == campos["System.Title"]
    linhas.append(f"  {'OK' if ok else 'x '} bug {novo}" + ("" if ok else " DIVERGÊNCIA: título diferente do plano"))
    for a in plano["arquivos"]:
        if a["papel"] == "anexo":
            ok = a["nome"] in tem
            linhas.append(f"  {'OK' if ok else 'x '} {a['nome']}" + ("" if ok else " DIVERGÊNCIA: não está no bug, anexe à mão"))
    return novo, linhas
