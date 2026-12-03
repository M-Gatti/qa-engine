"""Comando qa: um subcomando por etapa. Resumo curto na tela, detalhe em arquivo.
Código de saída: 0 ok, 1 falha de teste ou de etapa, 2 trava ou configuração."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import __version__
from . import evidencias as ev
from . import executar as ex
from . import plano as pl
from . import relatorio as rl
from .ado import ErroApi, ErroTrava
from .config import ErroConfig, carregar

MODELO_TESTE = """// PBI {pbi}: testes web. Roda em todos os perfis do qa.config.yaml (um projeto por perfil).
// Nome do teste = ID do caso + título (ex.: 'CT-01 Exibe a agenda do dia').
// Use "perfil" para variar o esperado por perfil. Ajudas: destacar, clicarVisivel, verNaSecao.
import {{ test, expect }} from '../../.qa/motor/fixtures';
import {{ clicarVisivel, verNaSecao, pausaFinal }} from '../../.qa/motor/interacao';

test.describe('PBI {pbi}', () => {{
  test('CT-01 <título do caso>', async ({{ page, perfil }}) => {{
    await page.goto('/');
    // passos do caso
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
        arq.write_text(MODELO_TESTE.format(pbi=a.pbi), encoding="utf-8")
    (cfg.raiz / cfg.pasta_manual / a.pbi).mkdir(parents=True, exist_ok=True)
    print(f"criado: {ex._rel(cfg, arq)}")
    print(f"vídeos manuais do mobile vão em: {cfg.pasta_manual}/{a.pbi}/")
    return 0


def cmd_executar(a) -> int:
    cfg = carregar()
    perfis = ex.perfis_da_pbi(cfg, a.pbi, a.perfil)
    pasta_testes = ex.pasta_testes_pbi(cfg, a.pbi)
    if not pasta_testes.exists() or not any(pasta_testes.glob("*.spec.ts")):
        print(f"sem testes em {ex._rel(cfg, pasta_testes)}/ (crie com: qa novo {a.pbi})")
        return 2
    vencidas = [p for p in ex.sessoes(perfis) if not ex.sessao_valida(cfg, p.sessao)]
    if vencidas:
        print(f"renovando sessão: {', '.join(p.sessao for p in vencidas)}")
        cod, linhas = ex.login(cfg, vencidas, headed=a.headed)
        if cod != 0:
            print("\n".join(linhas))
            return 1
    pasta = ex.nova_pasta_execucao(cfg, a.pbi)
    log = pasta / "execucao.log"
    t0 = time.time()
    codigo, sem_rel = ex.executar_testes(cfg, a.pbi, perfis, pasta, headed=a.headed, grep=a.grep)
    resumo = rl.ler(pasta / "relatorio.json")
    if sem_rel:
        print(f"o Playwright não gerou relatório para: {', '.join(sem_rel)} (código {codigo}). Veja: {ex._rel(cfg, log)}")
        if not resumo.casos:
            return 1
    if not resumo.casos:
        print(f"nenhum teste rodou (filtro ou pasta vazia). Veja: {ex._rel(cfg, log)}")
        return 1
    status = "APROVADO" if resumo.aprovado else "REPROVADO"
    if sem_rel:
        status = "REPROVADO"
    print(f"qa executar {a.pbi}: {status} | {resumo.placar()} | {time.time() - t0:.0f}s")
    print("\n".join(rl.linhas_resumo(resumo)))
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
    else:
        print("  última execução: nenhuma")
    evd = cfg.dir_pbi(a.pbi) / "evidencias"
    n = len([f for f in evd.glob('*') if f.is_file()]) if evd.exists() else 0
    print(f"  evidências: {n} arquivo(s)")
    pj = cfg.dir_pbi(a.pbi) / "plano.json"
    if pj.exists():
        d = json.loads(pj.read_text(encoding="utf-8"))
        print(f"  plano: Task {d['task']}, hash {d['hash']}{' (BLOQUEADO)' if d.get('bloqueios') else ''}")
    aj = cfg.dir_pbi(a.pbi) / "aplicado.json"
    if aj.exists():
        d = json.loads(aj.read_text(encoding="utf-8"))
        print(f"  aplicado: {len(d['anexados'])} anexo(s) na Task {d['task']}"
              f"{', faltando ' + str(len(d['faltando'])) if d['faltando'] else ''}")
    return 0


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
    s.set_defaults(f=cmd_login)

    s = sub.add_parser("novo", help="cria testes/<pbi>/ com o modelo")
    s.add_argument("pbi")
    s.set_defaults(f=cmd_novo)

    s = sub.add_parser("executar", help="roda os testes da PBI em todos os perfis")
    s.add_argument("pbi")
    s.add_argument("--perfil")
    s.add_argument("--grep", help="só testes cujo título casa com o texto")
    s.add_argument("--headed", action="store_true")
    s.set_defaults(f=cmd_executar)

    s = sub.add_parser("rodar", help="executar + evidencias em sequência")
    s.add_argument("pbi")
    s.add_argument("--perfil")
    s.add_argument("--grep")
    s.add_argument("--headed", action="store_true")
    s.add_argument("--mesmo-reprovado", action="store_true", help="gera evidência mesmo com falha")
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

    s = sub.add_parser("status", help="estado da PBI sem rodar nada")
    s.add_argument("pbi")
    s.set_defaults(f=cmd_status)
    return p


def main(argv: list[str] | None = None) -> int:
    _saida_para_utf8()
    args = montar_parser().parse_args(argv)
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
