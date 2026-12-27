"""Comando qa: um subcomando por etapa. Resumo curto na tela, detalhe em arquivo.
Código de saída: 0 ok, 1 falha de teste ou de etapa, 2 trava ou configuração."""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from . import __version__
from . import analise as an
from . import evidencias as ev
from . import limpar as lp
from . import executar as ex
from . import pbi as pb
from . import plano as pl
from . import relatorio as rl
from . import revisao as rv
from . import sugerir as sg
from .ado import ErroApi, ErroTrava
from .config import ErroConfig, carregar

MODELO_TESTE = """// PBI {pbi}: os mesmos casos em todos os perfis; só o esperado muda, em ESPERADO.
// Nome do teste = ID do caso + título. Cada caso cita os CAs/RGNs que cobre (casos.md).
import {{ test, expect }} from '../../.qa/motor/fixtures';
import {{ clicarVisivel, verNaSecao, pausaFinal }} from '../../.qa/motor/interacao';

const ESPERADO: Record<string, Record<string, string>> = {{
{esperado}}};

test.describe('PBI {pbi}', () => {{
  test('CT-01 <título do caso>', async ({{ page, perfil }}) => {{
    const e = ESPERADO[perfil];
    await page.goto('/');
    // passos do caso; confira com e.<chave>
    await pausaFinal(page);
  }});
}});
"""


def _saida_para_utf8() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def cmd_setup(a) -> int:
    from .setup import rodar
    return rodar(Path.cwd(), instalar=not a.checar)


def cmd_login(a) -> int:
    cfg = carregar()
    perfis = cfg.escolher_perfis(a.perfil)
    print(f"qa login: {len(perfis)} perfil(is)")
    codigo, linhas = ex.login(cfg, perfis, forcar=a.forcar, headed=a.headed)
    print("\n".join(linhas))
    return codigo


def cmd_novo(a) -> int:
    cfg = carregar()
    pasta = ex.pasta_testes_pbi(cfg, a.pbi)
    arq = pasta / f"{a.pbi}.spec.ts"
    if arq.exists():
        print(f"já existe: {ex._rel(cfg, arq)}")
        return 0
    pasta.mkdir(parents=True, exist_ok=True)
    modelo_projeto = cfg.raiz / cfg.pasta_testes / "_modelo.spec.ts"
    if modelo_projeto.exists():
        arq.write_text(modelo_projeto.read_text(encoding="utf-8").replace("{pbi}", a.pbi), encoding="utf-8")
    else:
        nomes = a.perfis.split(",") if a.perfis else [p.nome for p in cfg.perfis]
        esperado = "".join(f"  '{n}': {{}},\n" for n in nomes)
        arq.write_text(MODELO_TESTE.format(pbi=a.pbi, esperado=esperado), encoding="utf-8")
    if a.perfis:
        (pasta / ex.ARQUIVO_FILTRO).write_text(f"perfis: [{a.perfis}]\n", encoding="utf-8")
    (cfg.raiz / cfg.pasta_manual / a.pbi).mkdir(parents=True, exist_ok=True)
    print(f"criado: {ex._rel(cfg, arq)}")
    for outra, r in pb.parecidas(cfg, a.pbi)[:3]:
        print(f"AVISO: o texto é {r:.0%} igual ao da PBI {outra}. Prefira um spec só, em {cfg.pasta_testes}/{outra}/, "
              "com o que muda por perfil em ESPERADO, e cite as duas PBIs nos casos")
    print(f"vídeos manuais do mobile vão em: {cfg.pasta_manual}/{a.pbi}/")
    print(f"Cursor, chat novo: @.qa/prompts/1-pbi.md PBI {a.pbi}  (depois do aprovado: @.qa/prompts/2-testes.md PBI {a.pbi})")
    return 0


def cmd_copiar(a) -> int:
    """PBI parecida: copia spec, casos e perfis de outra PBI, trocando o número. Sem IA."""
    cfg = carregar()
    origem, destino = ex.pasta_testes_pbi(cfg, a.origem), ex.pasta_testes_pbi(cfg, a.pbi)
    if not origem.is_dir():
        print(f"não existe: {ex._rel(cfg, origem)}")
        return 1
    if destino.exists() and any(destino.iterdir()):
        print(f"já existe e não está vazia: {ex._rel(cfg, destino)}")
        return 1
    destino.mkdir(parents=True, exist_ok=True)
    for f in origem.glob("*"):
        if f.is_file() and f.suffix in (".ts", ".md", ".yaml") and f.name not in ("casos-ia.md", "comentario.md"):
            nome = f.name.replace(a.origem, a.pbi)
            (destino / nome).write_text(f.read_text(encoding="utf-8").replace(a.origem, a.pbi), encoding="utf-8")
    if a.perfis:
        (destino / ex.ARQUIVO_FILTRO).write_text(f"perfis: [{a.perfis}]\n", encoding="utf-8")
    (cfg.raiz / cfg.pasta_manual / a.pbi).mkdir(parents=True, exist_ok=True)
    print(f"copiado de {a.origem}: {ex._rel(cfg, destino)}")
    print(f"agora: qa executar {a.pbi}; só se falhar, Cursor com a linha do erro")
    return 0


def cmd_custo(a) -> int:
    """Custo por PBI em <pasta_testes>/custo.csv: data;pbi;prompts;tokens;minutos."""
    cfg = carregar()
    arq = cfg.raiz / cfg.pasta_testes / "custo.csv"
    if a.prompts is not None:
        novo = not arq.exists()
        with arq.open("a", encoding="utf-8") as f:
            f.write(("data;pbi;prompts;tokens;minutos\n" if novo else "")
                    + f"{datetime.now():%Y-%m-%d};{a.pbi};{a.prompts};{a.tokens};{a.minutos}\n")
    linhas = [l.split(";") for l in arq.read_text(encoding="utf-8").splitlines()[1:]] if arq.exists() else []
    for l in linhas:
        if l[1] == a.pbi or a.pbi == "todas":
            print(f"{l[0]}  PBI {l[1]}: {l[2]} prompt(s), {l[3]} tokens, {l[4]} min")
    return 0


def _nao_conferido(cfg, pbi: str, resumo) -> list[str]:
    pasta = ex.pasta_testes_pbi(cfg, pbi)
    aprovados = pasta / rv.APROVADO
    casos = set(rv.casos(aprovados.read_text(encoding="utf-8"))) if aprovados.exists() else set()
    testes = "\n".join(f.read_text(encoding="utf-8") for f in sorted(pasta.glob("*.spec.ts")))
    return rl.nao_conferido(resumo, casos, testes, [p.nome for p in ex.perfis_da_pbi(cfg, pbi, None)])


def cmd_sugerir(a) -> int:
    cfg = carregar()
    pasta = ex.ultima_execucao(cfg, a.pbi)
    if not pasta:
        print(f"sem execução de {a.pbi}: rode qa executar {a.pbi}")
        return 2
    linhas = sg.sugerir(cfg, rl.ler(pasta / "relatorio.json"), pasta)
    print(f"qa sugerir {a.pbi}: execução {pasta.name}" + ("" if linhas else ", nenhuma falha de elemento"))
    print("\n".join(linhas[:40] + (["  nada foi alterado: mudou de propósito? troque o locator. Não mudou? é bug."] if linhas else [])))
    return 0


def cmd_executar(a) -> int:
    cfg = carregar()
    perfis = ex.perfis_da_pbi(cfg, a.pbi, a.perfil)
    pasta_testes = ex.pasta_testes_pbi(cfg, a.pbi)
    if not pasta_testes.exists() or not any(pasta_testes.glob("*.spec.ts")):
        print(f"sem testes em {ex._rel(cfg, pasta_testes)}/ (crie com: qa novo {a.pbi})")
        return 2
    vencidas = [p for p in ex.sessoes(perfis) if ex.precisa_login(cfg, p) and not ex.sessao_valida(cfg, p.sessao)]
    if vencidas:
        print(f"renovando sessão: {', '.join(p.sessao for p in vencidas)}")
        cod, linhas = ex.login(cfg, vencidas, headed=a.headed)
        if cod != 0:
            print("\n".join(linhas))
            return 1
    pasta = ex.nova_pasta_execucao(cfg, a.pbi)
    log = pasta / "execucao.log"
    t0 = time.time()
    if getattr(a, "com_massa", False):
        cod_m, arq_m = ex.gerar_massa(cfg, a.pbi, perfis, pasta)
        if cod_m != 0:
            print(f"massa falhou (código {cod_m}): nada foi executado. Veja: {ex._rel(cfg, pasta / 'massa.log')}")
            return 1
        print(f"massa gerada: {ex._rel(cfg, arq_m)}")
    codigo, sem_rel = ex.executar_testes(cfg, a.pbi, perfis, pasta, headed=a.headed, grep=a.grep)
    resumo = rl.ler(pasta / "relatorio.json")
    if sem_rel:
        print(f"o Playwright não gerou relatório para: {', '.join(sem_rel)} (código {codigo}). Veja: {ex._rel(cfg, log)}")
        if not resumo.casos:
            return 1
    if not resumo.casos:
        filtro = ex.filtro_pbi(cfg, a.pbi)
        com_regra = [p.nome for p in perfis if filtro.get(p.nome) or filtro.get("ignorar")]
        if com_regra:
            print(f"nenhum teste rodou: o {ex.ARQUIVO_FILTRO} da PBI tira todos os casos que existem para "
                  f"{', '.join(com_regra)} (a pasta só tem casos de outros perfis?). Veja: {ex._rel(cfg, log)}")
        else:
            print(f"nenhum teste rodou (filtro ou pasta vazia). Veja: {ex._rel(cfg, log)}")
        return 1
    status = "APROVADO" if resumo.aprovado else "REPROVADO"
    if sem_rel:
        status = "REPROVADO"
    an.gravar_historico(cfg, a.pbi, pasta, resumo)
    print(f"qa executar {a.pbi}: {status} | {resumo.placar()} | {time.time() - t0:.0f}s")
    print("\n".join(rl.linhas_resumo(resumo) + _nao_conferido(cfg, a.pbi, resumo)))
    if sg.falhas_de_elemento(resumo):
        print(f"  elemento não encontrado: rode qa explorar <tela> e depois qa sugerir {a.pbi}")
    hist = an.ler_historico(an.arquivo_historico(cfg, a.pbi))
    inst, rec = an.instaveis(hist), an.recorrentes(hist)
    if inst:
        print(f"  instáveis: {len(inst)} (passam e falham entre execuções; veja qa status {a.pbi})")
    if rec:
        print(f"  falham sempre: {len(rec)} (3 execuções seguidas)")
    print(f"  detalhe: {ex._rel(cfg, pasta)}/ (relatorio.json, execucao.log)")
    if resumo.aprovado:
        print(f"próximo: qa evidencias {a.pbi}")
    return 0 if resumo.aprovado and not sem_rel else 1


def cmd_rodar(a) -> int:
    """executar + evidencias (só gera evidência se aprovado, ou se --mesmo-reprovado)."""
    codigo = cmd_executar(a)
    if codigo == 2 or (codigo != 0 and not a.mesmo_reprovado):
        return codigo
    print()
    return cmd_evidencias(a) or codigo


def cmd_evidencias(a) -> int:
    cfg = carregar()
    pasta = ex.ultima_execucao(cfg, a.pbi)
    if not pasta:
        print(f"sem execução de {a.pbi}: rode qa executar {a.pbi}")
        return 2
    resumo = rl.ler(pasta / "relatorio.json")
    destino, arquivos, avisos = ev.gerar(cfg, a.pbi, pasta, resumo)
    print(f"qa evidencias {a.pbi}: execução {pasta.name} ({'APROVADO' if resumo.aprovado else 'REPROVADO'})")
    for f in arquivos:
        print(f"  {f.name}  {f.stat().st_size / 1048576:.2f} MB")
    for av in avisos:
        print(f"  aviso: {av}")
    print(f"  pasta: {ex._rel(cfg, destino)}/")
    print(f"próximo: qa plano {a.pbi} --task <id da Task de QA>")
    return 0 if resumo.aprovado else 1


def cmd_plano(a) -> int:
    cfg = carregar()
    plano = pl.montar(cfg, a.pbi, a.task)
    _, md = pl.gravar(cfg, plano)
    print(f"qa plano {a.pbi}: Task {plano.task} ({plano.tipo_task}) {plano.titulo_task[:60]}")
    for av in plano.avisos:
        print(f"  AVISO: {av}")
    for arq in plano.arquivos:
        print(f"  {arq['acao']:<7} {arq['nome']}  {arq['bytes'] / 1048576:.2f} MB")
    for b in plano.bloqueios:
        print(f"  BLOQUEADO: {b}")
    print(f"  plano: {pl.rel(cfg, md)}")
    if plano.bloqueios:
        return 2
    print(f"hash: {plano.hash}")
    print(f"para aplicar: qa aplicar {a.pbi} --hash {plano.hash}")
    return 0


def cmd_aplicar(a) -> int:
    cfg = carregar()
    linhas = pl.aplicar(cfg, a.pbi, a.hash)
    print(f"qa aplicar {a.pbi}: Task {pl.task_do_plano(cfg, a.pbi)}")
    print("\n".join(linhas))
    return 1 if any("DIVERGÊNCIA" in l for l in linhas) else 0


def cmd_status(a) -> int:
    cfg = carregar()
    print(f"qa status {a.pbi} ({cfg.projeto})")
    sess = []
    for p in ex.sessoes(cfg.perfis):
        idade = ex.idade_sessao_h(cfg, p.sessao)
        if idade is None:
            sess.append(f"{p.sessao}: sem sessão")
        else:
            sess.append(f"{p.sessao}: {'ok' if ex.sessao_valida(cfg, p.sessao) else 'vencida'} ({idade:.1f}h)")
    print("  sessões: " + "; ".join(sess))
    testes = list(ex.pasta_testes_pbi(cfg, a.pbi).glob("*.spec.ts"))
    perfis = [p.nome for p in ex.perfis_da_pbi(cfg, a.pbi, None)]
    print(f"  testes: {len(testes)} arquivo(s) em {cfg.pasta_testes}/{a.pbi}/ | perfis: {', '.join(perfis)}")
    pasta = ex.ultima_execucao(cfg, a.pbi)
    if pasta:
        r = rl.ler(pasta / "relatorio.json")
        print(f"  última execução: {pasta.name} {'APROVADO' if r.aprovado else 'REPROVADO'} ({r.placar()})")
        print("".join(l + "\n" for l in _nao_conferido(cfg, a.pbi, r)), end="")
    else:
        print("  última execução: nenhuma")
    evd = cfg.dir_pbi(a.pbi) / "evidencias"
    from .evidencias import arquivos_atuais
    n = len(arquivos_atuais(evd))
    print(f"  evidências: {n} arquivo(s)")
    pj = cfg.dir_pbi(a.pbi) / "plano.json"
    if pj.exists():
        d = json.loads(pj.read_text(encoding="utf-8"))
        print(f"  plano: Task {d['task']}, hash {d['hash']}{' (BLOQUEADO)' if d.get('bloqueios') else ''}")
    hist = an.ler_historico(an.arquivo_historico(cfg, a.pbi))
    for perfil, teste in an.instaveis(hist)[:3]:
        print(f"  instável: [{perfil}] {teste[-70:]}")
    for perfil, teste, cat in an.recorrentes(hist)[:3]:
        print(f"  falha sempre: [{perfil}] {teste[-60:]} ({cat})")
    aj = cfg.dir_pbi(a.pbi) / "aplicado.json"
    if aj.exists():
        d = json.loads(aj.read_text(encoding="utf-8"))
        print(f"  aplicado: {len(d['anexados'])} anexo(s) na Task {d['task']}"
              f"{', faltando ' + str(len(d['faltando'])) if d['faltando'] else ''}")
    return 0


def cmd_perfis(a) -> int:
    """Perfis, contas e sessões. Mostra só nomes de variáveis e se estão definidas; nunca o valor."""
    cfg = carregar()
    amb = cfg.ambiente()
    print(f"qa perfis ({cfg.projeto}): {len(cfg.perfis)} perfil(is)")
    faltando = 0
    for p in cfg.perfis:
        partes = []
        if p.usuario_env or p.senha_env:
            conta = p.usuario_env or "-"
            def_u = bool(p.usuario_env and amb.get(p.usuario_env))
            def_s = bool(p.senha_env and amb.get(p.senha_env))
            ok = (def_u or not p.usuario_env) and (def_s or not p.senha_env)
            faltando += not ok
            partes.append(f"conta {conta} ({'definida' if ok else 'FALTA no .env'})")
        else:
            partes.append("conta pelo login do projeto" if cfg.login.get("comando") else "sem conta")
        if p.sessao != p.nome:
            partes.append(f"sessão de {p.sessao}")
        idade = ex.idade_sessao_h(cfg, p.sessao)
        if idade is None:
            partes.append("sem sessão")
        else:
            exp = ex._expira_em(cfg, p.sessao)
            fonte = "validade gravada pelo login" if exp else f"limite de {cfg.sessao_validade_horas:g}h"
            partes.append(f"sessão {'ok' if ex.sessao_valida(cfg, p.sessao) else 'vencida'} ({idade:.1f}h, {fonte})")
        if p.nota:
            partes.append(f"nota: {p.nota}")
        print(f"  {p.nome:<20} " + " · ".join(partes))
    if faltando:
        print(f"  {faltando} perfil(is) com variável faltando no .env")
    return 1 if faltando else 0


def cmd_revisao(a) -> int:
    cfg = carregar()
    pasta = ex.pasta_testes_pbi(cfg, a.pbi)
    try:
        d = rv.registrar(pasta)
    except rv.ErroRevisao as e:
        print(f"PARADO: {e}")
        return 2
    print(f"qa revisao {a.pbi}: {rv.frase(d)}")
    for chave, rot in (("ajustados", "ajustados"), ("descartados", "descartados"), ("acrescentados", "acrescentados pelo QA")):
        if d[chave]:
            print(f"  {rot}: {', '.join(d[chave])}")
    print(f"  arquivo: {ex._rel(cfg, pasta / rv.REGISTRO)}")
    return 0


def cmd_resumo(a) -> int:
    cfg = carregar()
    linhas, dados = an.resumo_periodo(cfg, a.dias)
    md, h = an.gravar_resumo(cfg, linhas, dados)
    print("\n".join(linhas))
    print(f"  arquivo: {ex._rel(cfg, md)} e {ex._rel(cfg, h)}")
    return 0 if not dados["falharam"] else 1


def cmd_limpar(a) -> int:
    cfg = carregar()
    if a.hash:
        n, total = lp.aplicar(cfg, a.pbi, a.hash, lambda task: pl.cliente(cfg, task))
        print(f"qa limpar {a.pbi}: {n} arquivo(s) apagado(s), {total / 1048576:.1f} MB liberados")
        return 0
    if not a.task:
        print("informe --task <id> (para montar o plano) ou --hash <h> (para aplicar)")
        return 2
    plano = lp.montar(cfg, a.pbi, a.task, pl.cliente(cfg, a.task), a.pasta)
    arq = lp.gravar(cfg, plano, a.pasta)
    n = len(plano["arquivos"]) + len(plano["pastas"])
    mb = (sum(x["bytes"] for x in plano["arquivos"]) + sum(x["bytes"] for x in plano["pastas"])) / 1048576
    print(f"qa limpar {a.pbi}: Task {a.task} | {len(plano['arquivos'])} arquivo(s) anexado(s) e "
          f"{len(plano['pastas'])} pasta(s) de execução já enviadas | {mb:.1f} MB")
    for x in (plano["arquivos"] + plano["pastas"])[:6]:
        print(f"  apagar {x['caminho']}")
    if n > 6:
        print(f"  ... lista completa em {ex._rel(cfg, arq)}")
    if not n:
        print("  nada a apagar: nenhum arquivo local bate (nome e tamanho) com anexo da Task")
        return 0
    print(f"hash: {plano['hash']}")
    print(f"para apagar: qa limpar {a.pbi} --hash {plano['hash']}")
    return 0


def cmd_registrar(a) -> int:
    from . import registrar as rg
    cfg = carregar()
    cli_tp = rg.cliente(cfg)
    if a.hash:
        print(f"qa registrar {a.pbi}: aplicando no plano {cli_tp.plano_id}")
        linhas = rg.aplicar(cfg, a.pbi, a.hash, cli_tp)
        print("\n".join(linhas))
        return 1 if any("DIVERGÊNCIA" in l for l in linhas) else 0
    plano = rg.montar(cfg, a.pbi, cli_tp)
    md = rg.gravar(cfg, plano)
    print(f"qa registrar {a.pbi}: plano {plano['plano_id']} · {plano['nome']}")
    for i in plano["itens"][:10]:
        print(f"  {i['resultado']:<7} {i['caso']} -> caso {i['caso_ado']}, ponto {i['ponto']} ({len(i['arquivos'])} anexo(s))")
    if len(plano["itens"]) > 10:
        print(f"  ... mais {len(plano['itens']) - 10} em {ex._rel(cfg, md)}")
    for k, v in plano["fora"].items():
        if v:
            print(f"  fora ({k.replace('_', ' ')}): {', '.join(v[:6])}{' ...' if len(v) > 6 else ''}")
    if not plano["itens"]:
        print("  nada a registrar")
        return 2
    print(f"hash: {plano['hash']}")
    print(f"para registrar: qa registrar {a.pbi} --hash {plano['hash']}")
    return 0


def cmd_casos(a) -> int:
    from . import casos as cs, registrar as rg
    cfg = carregar()
    cli_tp = rg.cliente(cfg)
    if a.hash:
        linhas = cs.aplicar(cfg, a.pbi, a.hash, cli_tp)
        print(f"qa casos {a.pbi}: publicado no plano {cli_tp.plano_id}")
        print("\n".join(linhas))
        return 1 if any("DIVERGÊNCIA" in l for l in linhas) else 0
    plano = cs.montar(cfg, a.pbi, cli_tp)
    md = cs.gravar(cfg, plano)
    print(f"qa casos {a.pbi}: {len(plano['itens'])} caso(s) para o plano {plano['plano_id']} (nada foi gravado)")
    for i in plano["itens"][:12]:
        print(f"  {i['caso']} {i['titulo'][:70]} -> suíte {i['suite']}, {len(i['passos'])} passo(s)")
    for k, v in list(plano["fora"].items())[:12]:
        print(f"  fora {k}: {v}")
    print(f"  texto completo: {ex._rel(cfg, md)}")
    if not plano["itens"]:
        return 2
    print(f"para publicar: qa casos {a.pbi} --hash {plano['hash']}")
    return 0


def cmd_baixar(a) -> int:
    cfg = carregar()
    if a.limpar:
        print(f"qa baixar: {pb.limpar(cfg, 0)} texto(s) de PBI apagado(s)")
        return 0
    if not a.pbi:
        print("informe o número da PBI (ou --limpar)")
        return 2
    velhos, erros = pb.limpar(cfg), 0
    if velhos:
        print(f"{velhos} texto(s) antigo(s) apagado(s)")
    for pbi in a.pbi:
        try:
            arq, campos = pb.baixar(cfg, pbi)
            print(f"{pbi}: {campos.get('System.State', '')} | {campos.get('System.Title', '')[:80]} -> {ex._rel(cfg, arq)}")
        except ErroApi as e:  # uma PBI com erro não impede as outras
            erros += 1
            print(f"{pbi}: ERRO {e}")
    return 1 if erros else 0


def cmd_bug(a) -> int:
    from . import bug
    cfg, arquivo = carregar(), Path(a.arquivo)
    if a.hash:
        novo, linhas = bug.aplicar(cfg, arquivo, a.hash)
        print(f"qa bug: criado {novo}")
        print("\n".join(linhas))
        return 1 if any("DIVERGÊNCIA" in l for l in linhas) else 0
    p = bug.planejar(cfg, arquivo)
    print(f"qa bug {arquivo.name}: {p['tipo']} filho da PBI {p['pbi']} {p['titulo_pbi'][:60]} (nada foi gravado)")
    print(f"  Título: {p['campos']['System.Title']}")
    for rotulo, valor in p["secoes"].items():
        print(f"  {rotulo}: {valor.strip()}")
    print(f"  Sprint: {p['campos']['System.IterationPath']}")
    for x in p["arquivos"]:
        print(f"  {x['papel']}: {x['nome']}  {x['bytes'] / 1048576:.2f} MB")
    for e in p["existentes"]:
        print(f"  a PBI já tem: {e['id']} {e['estado']} | {e['titulo'][:80]}")
    for b in p["bloqueios"]:
        print(f"  BLOQUEADO: {b}")
    if p["bloqueios"]:
        return 2
    print(f"para criar: qa bug {a.arquivo} --hash {p['hash']}")
    return 0


def cmd_fechar(a) -> int:
    from . import fechar
    cfg = carregar()
    if a.hash:
        linhas = fechar.aplicar(cfg, a.pbi, a.hash)
        print(f"qa fechar {a.pbi}:")
        print("\n".join(linhas))
        return 1 if any("DIVERGÊNCIA" in l for l in linhas) else 0
    p = fechar.planejar(cfg, a.pbi, a.task)
    print(f"qa fechar {a.pbi} (nada foi gravado)")
    for i in p["itens"]:
        print(f"  {i['alvo']} {i['id']} {i['titulo'][:60]}")
        print(f"    estado: {i['estado']}" + (f" > {i['muda']['System.State']}" if "System.State" in i["muda"] else " (fica)"))
        resp = i["responsavel"] or "ninguém"
        print(f"    responsável: {resp}" + (f" > {i['muda']['System.AssignedTo'] or 'ninguém'}" if "System.AssignedTo" in i["muda"]
                                             else " (fica)") + (" | com comentário" if i["comentar"] else ""))
    if any(i["comentar"] for i in p["itens"]):
        print("  comentário:\n" + "\n".join(f"    {l}" for l in p["comentario"].splitlines()))
    for c in p["citados"]:
        print(f"  cita {c[:90]}")
    for x in p["avisos"]:
        print(f"  AVISO: {x}")
    for b in p["bloqueios"]:
        print(f"  BLOQUEADO: {b}")
    if p["bloqueios"]:
        return 2
    if not any(i["muda"] or i["comentar"] for i in p["itens"]):
        print("  nada a mudar")
        return 0
    print(f"para fechar: qa fechar {a.pbi} --hash {p['hash']}")
    return 0


def cmd_importar(a) -> int:
    from . import casos as cs, registrar as rg
    cfg = carregar()
    ids = [int(x) for x in a.ids.split(",")] if a.ids else None
    arq, novos, tinha = cs.importar(cfg, a.pbi, rg.cliente(cfg), ids, a.suite)
    if not arq:
        print(f"qa importar {a.pbi}: nada novo ({tinha} já no PC). Sem ligação com a PBI? Use --ids ou --suite")
        return 0
    print(f"qa importar {a.pbi}: {novos} caso(s) em {ex._rel(cfg, arq)}, {tinha} já no PC")
    print(f"próximo: @.qa/prompts/2-testes.md PBI {a.pbi}")
    return 0


def cmd_promover(a) -> int:
    from . import regressao as rgs
    cfg = carregar()
    if a.tirar:
        rgs.tirar(cfg, a.pbi)
        print(f"qa promover {a.pbi}: saiu da regressão")
        return 0
    entrada, fora = rgs.promover(cfg, a.pbi)
    print(f"qa promover {a.pbi}: na regressão")
    for k, v in entrada["perfis"].items():
        print(f"  {k}: {', '.join(v)}")
    for k, v in fora.items():
        print(f"  fora {k}: {v}")
    return 0


def cmd_regressao(a) -> int:
    from . import regressao as rgs
    cfg = carregar()
    print("qa regressao")
    dados, pasta = rgs.rodar(cfg, a.pbi.split(",") if a.pbi else None)
    print("\n".join(rgs.linhas(dados)))
    print(f"  detalhe: {ex._rel(cfg, pasta)}/ (resumo.md, junit.xml)")
    return 1 if any(r["status"] == "falhou" for r in dados["resultados"]) else 0


def cmd_cobertura(a) -> int:
    from . import regressao as rgs
    cob = rgs.cobertura(carregar())
    total, sem = sum(n for n, _ in cob.values()), sum(len(s) for _, s in cob.values())
    print(f"qa cobertura: {total - sem} de {total} caso(s) do Test Plans com teste")
    for pbi, (n, faltam) in sorted(cob.items(), key=lambda x: -len(x[1][1])):
        if faltam:
            print(f"  {pbi}: faltam {len(faltam)} de {n} ({', '.join(faltam[:8])}{' ...' if len(faltam) > 8 else ''})")
    return 0


def cmd_explorar(a) -> int:
    from . import explorar as xp
    cfg = carregar()
    perfis = cfg.escolher_perfis(a.perfil) if a.perfil else cfg.perfis[:1]
    fechar = [x.strip() for x in a.fechar.split(",") if x.strip()] if a.fechar else None
    op = xp.opcoes(cfg, a.tela, rota=a.rota, fechar=fechar, visitar_links=a.visitar_links,
                   com_valores=a.com_valores, sem_sessao=a.sem_sessao, simular=a.simular)
    codigo, linhas = xp.explorar(cfg, a.tela, perfis, op, headed=a.headed)
    print("\n".join(linhas))
    return codigo


def montar_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="qa", description="qa-engine: um comando por etapa de QA")
    p.add_argument("--version", action="version", version=f"qa-engine {__version__}")
    sub = p.add_subparsers(dest="comando", required=True)

    s = sub.add_parser("setup", help="confere e prepara o projeto")
    s.add_argument("--checar", action="store_true", help="só confere, não instala nada")
    s.set_defaults(f=cmd_setup)

    s = sub.add_parser("login", help="login por perfil (sessão em .auth/)")
    s.add_argument("--perfil", help="perfis separados por vírgula (padrão: todos)")
    s.add_argument("--forcar", action="store_true", help="refaz mesmo com sessão válida")
    s.add_argument("--headed", action="store_true", help="mostra o navegador (MFA)")
    s.add_argument("--navegador", choices=["auto", "chromium", "headless", "chrome", "msedge"], help="navegador: auto, chromium (completo), headless (shell leve), chrome ou msedge (sobrepõe navegador.canal)")
    s.set_defaults(f=cmd_login)

    s = sub.add_parser("novo", aliases=["nova"], help="cria testes/<pbi>/ com o modelo (mesmos casos em todos os perfis)")
    s.add_argument("pbi")
    s.add_argument("--perfis", help="perfis do escopo da PBI, separados por vírgula (grava perfis.yaml)")
    s.set_defaults(f=cmd_novo)
    s = sub.add_parser("copiar", help="PBI parecida: copia testes e casos de outra PBI (sem IA)")
    s.add_argument("origem", help="PBI já aprovada")
    s.add_argument("pbi", help="PBI nova")
    s.add_argument("--perfis", help="perfis da PBI nova, separados por vírgula (grava perfis.yaml)")
    s.set_defaults(f=cmd_copiar)
    s = sub.add_parser("custo", help="registra e mostra o custo da PBI (prompts, tokens, minutos)")
    s.add_argument("pbi", help='número da PBI ou "todas"')
    s.add_argument("prompts", nargs="?", type=int)
    s.add_argument("tokens", nargs="?", default="")
    s.add_argument("minutos", nargs="?", default="")
    s.set_defaults(f=cmd_custo)

    s = sub.add_parser("executar", help="roda os testes da PBI em todos os perfis")
    s.add_argument("pbi")
    s.add_argument("--com-massa", action="store_true", help="roda o massa.comando do projeto antes")
    s.add_argument("--perfil")
    s.add_argument("--grep", help="só testes cujo título casa com o texto")
    s.add_argument("--headed", action="store_true")
    s.add_argument("--navegador", choices=["auto", "chromium", "headless", "chrome", "msedge"], help="navegador: auto, chromium (completo), headless (shell leve), chrome ou msedge (sobrepõe navegador.canal)")
    s.set_defaults(f=cmd_executar)

    s = sub.add_parser("rodar", help="executar + evidencias em sequência")
    s.add_argument("pbi")
    s.add_argument("--perfil")
    s.add_argument("--grep")
    s.add_argument("--headed", action="store_true")
    s.add_argument("--mesmo-reprovado", action="store_true", help="gera evidência mesmo com falha")
    s.add_argument("--com-massa", action="store_true", help="roda o massa.comando do projeto antes")
    s.add_argument("--navegador", choices=["auto", "chromium", "headless", "chrome", "msedge"], help="navegador: auto, chromium (completo), headless (shell leve), chrome ou msedge (sobrepõe navegador.canal)")
    s.set_defaults(f=cmd_rodar)

    s = sub.add_parser("evidencias", help="vídeos por perfil + manuais + PDF de resumo")
    s.add_argument("pbi")
    s.set_defaults(f=cmd_evidencias)

    s = sub.add_parser("plano", help="plano de anexos na Task de QA, com hash")
    s.add_argument("pbi")
    s.add_argument("--task", type=int, required=True, help="ID da Task de QA")
    s.set_defaults(f=cmd_plano)

    s = sub.add_parser("aplicar", help="anexa na Task se o hash bater e confere")
    s.add_argument("pbi")
    s.add_argument("--hash", required=True)
    s.set_defaults(f=cmd_aplicar)

    s = sub.add_parser("resumo", help="resumo das execuções do período (todas as PBIs)")
    s.add_argument("--dias", type=float, default=1)
    s.set_defaults(f=cmd_resumo)

    s = sub.add_parser("limpar", help="apaga do PC o que já está anexado na Task (plano com hash)")
    s.add_argument("pbi")
    s.add_argument("--task", type=int, help="Task de QA onde as evidências foram anexadas")
    s.add_argument("--pasta", help="outra pasta de saída dentro do projeto (ex.: saídas antigas)")
    s.add_argument("--hash", help="hash do plano aprovado")
    s.set_defaults(f=cmd_limpar)

    s = sub.add_parser("registrar", help="resultado da última execução no Test Plans (plano com hash)")
    s.add_argument("pbi")
    s.add_argument("--hash", help="hash do plano aprovado")
    s.set_defaults(f=cmd_registrar)

    s = sub.add_parser("casos", help="publica o casos.md no Test Plans e guarda os IDs (plano com hash)")
    s.add_argument("pbi")
    s.add_argument("--hash", help="hash do plano aprovado")
    s.set_defaults(f=cmd_casos)

    s = sub.add_parser("baixar", help="texto da PBI num arquivo local (só leitura no Azure)")
    s.add_argument("pbi", nargs="*")
    s.add_argument("--limpar", action="store_true", help="apaga todos os textos baixados")
    s.set_defaults(f=cmd_baixar)

    s = sub.add_parser("bug", help="cria o bug a partir de um arquivo .yaml (plano com hash)")
    s.add_argument("arquivo")
    s.add_argument("--hash", help="hash do plano aprovado")
    s.set_defaults(f=cmd_bug)

    s = sub.add_parser("fechar", help="comentário, estado e responsável da Task de QA e da PBI (plano com hash)")
    s.add_argument("pbi")
    s.add_argument("--task", type=int, help="Task de QA (padrão: a do qa plano)")
    s.add_argument("--hash", help="hash do plano aprovado")
    s.set_defaults(f=cmd_fechar)

    s = sub.add_parser("importar", help="traz casos do Test Plans para automatizar (só leitura no Azure)")
    s.add_argument("pbi")
    s.add_argument("--ids", help="IDs dos casos, separados por vírgula (padrão: os ligados à PBI)")
    s.add_argument("--suite", type=int, help="todos os casos de uma suíte")
    s.set_defaults(f=cmd_importar)

    s = sub.add_parser("promover", help="põe a PBI aprovada na regressão")
    s.add_argument("pbi")
    s.add_argument("--tirar", action="store_true", help="tira da regressão")
    s.set_defaults(f=cmd_promover)

    s = sub.add_parser("regressao", help="roda de novo tudo o que foi promovido e compara com a rodada anterior")
    s.add_argument("--pbi", help="só estas PBIs, separadas por vírgula")
    s.set_defaults(f=cmd_regressao)

    s = sub.add_parser("cobertura", help="casos do Test Plans que ainda não têm teste")
    s.set_defaults(f=cmd_cobertura)

    s = sub.add_parser("revisao", help="rascunho da IA × casos aprovados (casos-ia.md e casos.md)")
    s.add_argument("pbi")
    s.set_defaults(f=cmd_revisao)

    s = sub.add_parser("explorar", help="mapa da tela: elementos com locator, links, estados, APIs e Postman")
    s.add_argument("tela", help="nome da tela (explorar.telas.<tela> no qa.config.yaml)")
    s.add_argument("--perfil", help="perfis separados por vírgula (padrão: o primeiro do qa.config.yaml)")
    s.add_argument("--rota", help="caminho da tela (sobrepõe explorar.telas.<tela>.rota)")
    s.add_argument("--fechar", help="nomes dos botões que fecham tour/onboarding, separados por vírgula")
    s.add_argument("--visitar-links", action="store_true", help="abre cada link interno (só navegação) e registra o status")
    s.add_argument("--com-valores", action="store_true", help="guarda exemplos de valores das APIs (mascarados)")
    s.add_argument("--sem-sessao", action="store_true", help="explora sem login (tela pública)")
    s.add_argument("--simular", action="append", metavar="'MÉTODO url=500'",
                   help="falha forçada só no navegador: \"GET profiles/inventory=500\" ou \"GET x=remover:campo1,campo2\" (repetível)")
    s.add_argument("--headed", action="store_true", help="mostra o navegador")
    s.add_argument("--navegador", choices=["auto", "chromium", "headless", "chrome", "msedge"], help="navegador: auto, chromium (completo), headless (shell leve), chrome ou msedge (sobrepõe navegador.canal)")
    s.set_defaults(f=cmd_explorar)

    s = sub.add_parser("sugerir", help="elemento não encontrado: o que mudou na tela, pelos mapas do explorar (só mostra)")
    s.add_argument("pbi")
    s.set_defaults(f=cmd_sugerir)

    s = sub.add_parser("perfis", help="perfis, contas (só nomes) e sessões")
    s.set_defaults(f=cmd_perfis)

    s = sub.add_parser("status", help="estado da PBI sem rodar nada")
    s.add_argument("pbi")
    s.set_defaults(f=cmd_status)
    return p


def main(argv: list[str] | None = None) -> int:
    _saida_para_utf8()
    args = montar_parser().parse_args(argv)
    if getattr(args, "navegador", None):
        import os
        os.environ["QA_CANAL"] = args.navegador  # vale para esta execução; sobrepõe navegador.canal
    try:
        return args.f(args)
    except (ErroConfig, ErroTrava) as e:
        print(f"PARADO: {e}")
        return 2
    except ErroApi as e:
        print(f"ERRO na API: {e}")
        return 1
    except KeyboardInterrupt:
        print("interrompido")
        return 130


if __name__ == "__main__":
    sys.exit(main())
