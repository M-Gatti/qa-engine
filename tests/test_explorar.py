"""qa explorar: higiene, endpoints/Postman, opções e ponta a ponta na demo (com Newman, se houver)."""
from __future__ import annotations

import json
import os
import random
import re
import secrets
import shutil
import string
import subprocess
import sys
from pathlib import Path

import pytest

from qa_engine import explorar as xp
from qa_engine import higiene as hg
from qa_engine import postman as pm
from qa_engine.config import Config, ErroConfig, Perfil

RAIZ_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ_REPO / "demo"))


# ---------------------------------------------------------------- dados falsos gerados na hora

def cpf_falso() -> str:
    n = [random.randint(0, 9) for _ in range(9)]
    for _ in range(2):
        s = sum(v * p for v, p in zip(n, range(len(n) + 1, 1, -1)))
        n.append((s * 10 % 11) % 10)
    d = "".join(map(str, n))
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"


def jwt_falso() -> str:
    b = lambda k: secrets.token_urlsafe(k).replace("=", "")  # noqa: E731
    return "eyJ" + b(12) + "." + b(24) + "." + b(16)


def email_falso() -> str:
    return "".join(random.choices(string.ascii_lowercase, k=8)) + "@exemplo-falso.test"


# ---------------------------------------------------------------- higiene

def test_mascarar_e_url():
    cpf, jwt, email, tok = cpf_falso(), jwt_falso(), email_falso(), secrets.token_hex(24)
    texto = f"cpf {cpf} jwt {jwt} email {email} token {tok}"
    limpo = hg.mascarar(texto)
    for v in (cpf, jwt, email, tok):
        assert v not in limpo
    assert "<cpf>" in limpo and "<jwt>" in limpo and "<email>" in limpo and "<token>" in limpo
    url = hg.limpar_url(f"https://api.exemplo.test/u/{email}/notas?access_token={tok}&cpf={cpf}&pagina=2#x")
    assert tok not in url and cpf not in url and email not in url
    assert "access_token={{access_token}}" in url and "cpf=<cpf>" in url and "pagina=2" in url and "#" not in url
    # ID numérico comum continua (é o que agrupa endpoints)
    assert hg.limpar_url("https://a.test/api/turmas/123?ano=2026") == "https://a.test/api/turmas/123?ano=2026"


def test_cabecalhos_e_exemplo():
    jwt = jwt_falso()
    assert hg.limpar_cabecalho("Authorization", f"Bearer {jwt}") == "Bearer {{token}}"
    assert hg.limpar_cabecalho("x-api-key", secrets.token_hex(8)) == "{{x_api_key}}"
    assert hg.limpar_cabecalho("cookie", "a=b") == "{{cookie}}"
    assert hg.limpar_cabecalho("x-tenant", "demo") == "demo"
    ex = hg.limpar_exemplo({"nome": "Fulano", "email": email_falso(), "senha": "x", "itens": [{"cpf": cpf_falso(), "nota": 9.5}],
                            "obs": f"ligar para (41) 99999-1234 ou {email_falso()}"})
    assert ex["nome"] == "<nome>" and ex["email"] == "<email>" and ex["senha"] == "{{senha}}"
    assert ex["itens"][0] == {"cpf": "<cpf>", "nota": 9.5}
    assert "<telefone>" in ex["obs"] and "<email>" in ex["obs"]


def test_limpar_bruto_repassa_tudo():
    jwt, email = jwt_falso(), email_falso()
    bruto = {
        "chamadas": [{"url": f"https://a.test/x?token={jwt}", "cabecalhos": {"authorization": f"Bearer {jwt}"},
                      "resposta": {"exemplo": {"email": email}}}],
        "elementos": [{"nome": f"Olá {email}", "href": f"https://a.test/perfil?email={email}"}],
        "erros": [{"tipo": "console", "texto": f"falhou para {email}", "estado": "inicial"}],
        "url_final": f"https://a.test/home?code={jwt}", "titulo": "Portal", "navegacoes": [],
    }
    texto = json.dumps(hg.limpar_bruto(bruto))
    assert jwt not in texto and email not in texto


# ---------------------------------------------------------------- endpoints e Postman

def test_normalizar_e_agrupar():
    assert pm.normalizar_caminho("/api/alunos/123456/notas/2026-12-10") == "/api/alunos/:id/notas/:data"
    assert pm.normalizar_caminho("/api/x/3fa85f64-5717-4562-b3fc-2c963f66afa6") == "/api/x/:uuid"
    assert pm.normalizar_caminho("/api/turmas/AB12345") == "/api/turmas/:id"
    ch = [
        {"metodo": "GET", "url": "https://a.test/api/turmas/1", "status": 200, "ms": 100, "estado": "inicial",
         "cabecalhos": {"authorization": "Bearer {{token}}"}, "auth": ["bearer"],
         "resposta": {"tipo": "application/json", "forma": {"id": "number", "nome": "string"}}},
        {"metodo": "GET", "url": "https://a.test/api/turmas/2", "status": 200, "ms": 300, "estado": "inicial", "auth": ["bearer"]},
        {"metodo": "POST", "url": "https://b.test/api/visto", "status": 500, "ms": 50, "estado": "tour",
         "cabecalhos": {"content-type": "application/json"}, "auth": [], "corpo": {"tipo": "json", "forma": {"id": "number"}}},
    ]
    eps = pm.endpoints(ch)
    assert [(e["metodo"], e["caminho"], e["chamadas"]) for e in eps] == [("GET", "/api/turmas/:id", 2), ("POST", "/api/visto", 1)]
    assert eps[0]["ms_medio"] == 200 and eps[1]["com_erro"]
    col, amb = pm.colecao(eps, "demo · home", "https://a.test", "2026-12-10T10:00:00Z")
    assert col["info"]["schema"].endswith("v2.1.0/collection.json")
    pastas = {p["name"].split(" ")[0]: p for p in col["item"]}
    assert set(pastas) == {"baseUrl", "api_1"}
    get = pastas["baseUrl"]["item"][0]["request"]
    assert get["url"]["raw"] == "{{baseUrl}}/api/turmas/:id" and get["url"]["variable"][0]["key"] == "id"
    assert get["auth"]["type"] == "bearer" and not any(h["key"] == "authorization" for h in get["header"])
    testes = "\n".join(pastas["baseUrl"]["item"][0]["event"][0]["script"]["exec"])
    assert "to.have.status(200)" in testes and '["id", "nome"]' in testes and "below(2000)" in testes
    post = pastas["api_1"]["item"][0]
    assert json.loads(post["request"]["body"]["raw"]) == {"id": 0}
    assert "below(400)" in "\n".join(post["event"][0]["script"]["exec"])  # erro observado vira teste que falha
    chaves = {v["key"]: v for v in amb["values"]}
    assert chaves["baseUrl"]["value"] == "https://a.test" and chaves["token"]["value"] == "" and chaves["token"]["type"] == "secret"


# ---------------------------------------------------------------- opções

def _cfg(tmp_path, explorar=None) -> Config:
    return Config(raiz=tmp_path, projeto="p", base_url="https://a.test", perfis=[Perfil("aluno")], explorar=explorar or {})


def test_opcoes(tmp_path):
    with pytest.raises(ErroConfig, match="sem rota"):
        xp.opcoes(_cfg(tmp_path), "home")
    with pytest.raises(ErroConfig, match="inválido"):
        xp.opcoes(_cfg(tmp_path), "../x", rota="/")
    cfg = _cfg(tmp_path, {"fechar": ["Pular"], "telas": {"home": {"rota": "/h", "estados": [{"nome": "tour", "clicar": "Abrir"}]}}})
    op = xp.opcoes(cfg, "home")
    assert op["rota"] == "/h" and op["fechar"] == ["Pular"] and op["estados"] == [{"nome": "tour", "clicar": "Abrir"}]
    assert xp.opcoes(cfg, "home", rota="/outra", fechar=["Fechar"])["fechar"] == ["Fechar"]
    with pytest.raises(ErroConfig, match="nome e clicar"):
        xp.opcoes(_cfg(tmp_path, {"telas": {"home": {"rota": "/", "estados": [{"nome": "x"}]}}}), "home")


def test_manter_ultimas(tmp_path):
    for i in range(7):
        (tmp_path / f"2026121{i}-100000").mkdir()
    (tmp_path / "MAPA.md").write_text("x")
    xp.manter_ultimas(tmp_path, 5)
    assert sorted(d.name for d in tmp_path.iterdir() if d.is_dir())[0] == "20261212-100000"
    assert (tmp_path / "MAPA.md").exists()


# ---------------------------------------------------------------- ponta a ponta na demo

pular_e2e = pytest.mark.skipif(shutil.which("npx") is None or os.environ.get("QA_PULAR_E2E") == "1",
                               reason="sem Node ou QA_PULAR_E2E=1")


def qa(projeto: Path, *args: str) -> tuple[int, str]:
    r = subprocess.run([sys.executable, "-m", "qa_engine.cli", *args], cwd=projeto, capture_output=True,
                       text=True, encoding="utf-8", timeout=900)
    return r.returncode, r.stdout + r.stderr


def _newman() -> list[str] | None:
    if os.environ.get("QA_NEWMAN"):
        return [os.environ["QA_NEWMAN"]]
    exe = shutil.which("newman")
    return [exe] if exe else None


@pular_e2e
def test_explorar_ponta_a_ponta(tmp_path):
    import servidor_demo
    site = servidor_demo.iniciar(8765)
    try:
        projeto = tmp_path / "demo"
        shutil.copytree(RAIZ_REPO / "demo/projeto", projeto)
        shutil.copy(projeto / "env.demo", projeto / ".env")
        cod, out = qa(projeto, "setup")
        assert cod == 0, out
        assert (projeto / ".qa/motor/explorar/explorar.spec.ts").exists()
        assert (projeto / ".qa/prompts/6-mapa-para-testes.md").exists() and (projeto / "botoes/qa-explorar.bat").exists()
        assert "mapa/**/*.png" in (projeto / ".cursorignore").read_text(encoding="utf-8")

        cod, out = qa(projeto, "explorar", "nada")
        assert cod == 2 and "sem rota" in out, out

        # sessão vencida é renovada sozinha; dois perfis; links visitados; exemplos mascarados
        cod, out = qa(projeto, "explorar", "home", "--perfil", "aluno,docente", "--visitar-links", "--com-valores")
        assert cod == 0, out
        resumo = out[out.index("qa explorar home"):]
        assert len(resumo.splitlines()) <= 15, out
        assert "2/2 perfil(is)" in out and 'fechou "Pular"' in out and "estados: tour" in out, out
        assert "diferenças entre perfis:" in out and "Postman (aluno)" in out, out

        raiz = projeto / "mapa/home"
        execucao = (raiz / "ultima.txt").read_text(encoding="utf-8").strip()
        aluno = json.loads((raiz / execucao / "aluno/mapa.json").read_text(encoding="utf-8"))
        docente = json.loads((raiz / execucao / "docente/mapa.json").read_text(encoding="utf-8"))
        nomes = {e["nome"]: e for e in aluno["elementos"]}

        # tour registrado como estado e fechado; estado declarado reabriu o tour pelo banner
        estados = {s["nome"]: s for s in aluno["estados"]}
        assert {"sobreposição", "inicial", "tour"} <= set(estados)
        assert "Tour de boas-vindas" in estados["sobreposição"]["dialogos"]
        assert "Tour de boas-vindas" in estados["tour"]["dialogos"]
        assert aluno["sobreposicoes_fechadas"][0]["nome"] == "Pular"
        # carregamento tardio: as atividades só existem depois da rolagem
        assert any(n.startswith("Abrir Entrega do trabalho") for n in nomes), list(nomes)
        assert aluno["rolagem"]["trechos"] >= 2
        # locator conferido: único, papel + nome; test id preferido; rótulo para campo
        assert nomes["Conhecer o portal"]["locator"] == "page.getByRole('button', { name: 'Conhecer o portal', exact: true })"
        assert nomes["Conhecer o portal"]["unico"] is True
        assert nomes["Buscar"]["locator"].startswith("page.getByRole('searchbox'") or nomes["Buscar"]["locator"].startswith("page.getByLabel")
        assert nomes["Ver todas as atividades"]["sem_papel"] is True
        # diferença entre perfis: "Lançar frequência" só no docente
        assert "Lançar frequência" not in nomes and any(e["nome"] == "Lançar frequência" for e in docente["elementos"])
        indice = (raiz / "MAPA.md").read_text(encoding="utf-8")
        assert "Lançar frequência" in indice and "só em docente" in indice
        # links: sair nunca visitado; página antiga 404; externo só listado
        links = {lk["nome"]: lk for lk in aluno["links"]}
        assert "status" not in links["Sair"] and links["Página antiga"]["status"] == 404
        assert links["Biblioteca digital"]["tipo"] == "externo" and "status" not in links["Biblioteca digital"]
        assert links["Fale com o suporte"]["tipo"] == "e-mail"
        # APIs: agrupadas, com erro observado, forma da resposta
        eps = {f"{e['metodo']} {e['caminho']}": e for e in aluno["endpoints"]}
        assert {"GET /api/comunicados", "POST /api/visto", "GET /api/nao-existe", "GET /api/atividades"} <= set(eps)
        assert eps["GET /api/nao-existe"]["com_erro"] and "tour" not in eps["GET /api/atividades"]["estados"]
        assert eps["POST /rum"]["terceiro"] and not eps["GET /api/comunicados"]["terceiro"]
        assert not any("/rum" in a for a in aluno["achados"])
        assert aluno["resumo"]["terceiros"] == 1
        colecao = (raiz / execucao / "aluno/api/colecao.postman.json").read_text(encoding="utf-8")
        assert "/rum" not in colecao
        assert any("api/nao-existe" in a for a in aluno["achados"]) and any("falha simulada" in a for a in aluno["achados"])
        assert any("sem papel" in a for a in aluno["achados"]) and any("Página antiga" in a for a in aluno["achados"])
        md = (raiz / execucao / "aluno/mapa.md").read_text(encoding="utf-8")
        for trecho in ("## Achados", "## Elementos por seção", "### Comunicados", "### Próximas atividades", "## APIs do app", "## Terceiros", "## Estados"):
            assert trecho in md, trecho
        assert (raiz / execucao / "aluno/aria.yml").read_text(encoding="utf-8").strip()
        assert len(list((raiz / execucao / "aluno/telas").glob("*.png"))) >= 3
        assert not (raiz / execucao / "aluno/bruto.json").exists()

        # higiene: nada de senha, e-mail, token de sessão nem credencial da demo em arquivo nenhum
        sessao = json.loads((projeto / ".auth/aluno.json").read_text(encoding="utf-8"))
        token = json.loads(sessao["sessionStorage"][0]["itens"])["token"]
        proibidos = [token, "nao-deveria-ir", "aluno.teste@demo.test", "secretaria@demo.test", "demo-aluno", "demo-docente"]
        for arq in raiz.rglob("*"):
            if arq.is_file() and arq.suffix in (".json", ".md", ".yml", ".log"):
                texto = arq.read_text(encoding="utf-8", errors="replace")
                for p in proibidos:
                    assert p not in texto, f"{p[:6]}… vazou em {arq.relative_to(projeto)}"
        visto = json.loads((raiz / execucao / "aluno/mapa.json").read_text(encoding="utf-8"))
        post = [c for c in visto["chamadas"] if c["url"].endswith("/api/visto")][0]
        assert post["corpo"]["exemplo"] == {"comunicado": 1, "email": "<email>", "senha": "{{senha}}"}
        assert post["cabecalhos"]["authorization"] == "Bearer {{token}}"

        # coleção do Postman roda no Newman contra a API da demo (token informado na hora)
        col = raiz / execucao / "aluno/api/colecao.postman.json"
        amb = raiz / execucao / "aluno/api/ambiente.postman.json"
        newman = _newman()
        if newman:
            r = subprocess.run([*newman, "run", str(col), "-e", str(amb), "--env-var", f"token={token}",
                                "--reporters", "json", "--reporter-json-export", str(tmp_path / "newman.json")],
                               capture_output=True, text=True, timeout=300)
            rel = json.loads((tmp_path / "newman.json").read_text(encoding="utf-8"))
            falhas = [(f["source"]["name"], f["error"]["test"]) for f in rel["run"]["failures"]]
            # só o endpoint que já respondeu 404 na tela pode falhar
            assert falhas and all(n == "GET /api/nao-existe" for n, _ in falhas), (falhas, r.stdout[-2000:])
            assert rel["run"]["stats"]["requests"]["total"] >= 4

        # as duas opções do Chromium (no CI os dois estão instalados; local com QA_CANAL fixo, pula)
        if not os.environ.get("QA_CANAL"):
            for nav in ("headless", "chromium"):
                cod, out = qa(projeto, "explorar", "home", "--perfil", "aluno", "--navegador", nav)
                assert cod == 0 and "1/1 perfil(is)" in out, (nav, out)

        # segunda execução: índice mostra mudanças desde a anterior
        cod, out = qa(projeto, "explorar", "home", "--perfil", "aluno")
        assert cod == 0 and "mudanças em aluno desde" in out, out
        assert "## Mudanças desde" in (raiz / "MAPA.md").read_text(encoding="utf-8")

        # falha simulada só no navegador: 500 vira mensagem na tela; campo removido vira "indisponível"
        cod, out = qa(projeto, "explorar", "home", "--perfil", "aluno", "--simular", "GET /api/comunicados=500")
        assert cod == 0 and re.search(r"simulou /api/comunicados \(\d+x\)", out) and "Comunicados indisponíveis" in out, out
        sim = projeto / "mapa/home-simulado"
        ms = json.loads((sim / (sim / "ultima.txt").read_text(encoding="utf-8").strip() / "aluno/mapa.json").read_text(encoding="utf-8"))
        assert any("Comunicados indisponíveis" in a for a in ms["estrutura"]["alertas"])
        assert "## Falha simulada" in (sim.glob("*/aluno/mapa.md").__next__()).read_text(encoding="utf-8")
        cod, out = qa(projeto, "explorar", "home", "--perfil", "aluno", "--simular", "GET /api/comunicados=remover:titulo")
        ms = json.loads((sim / (sim / "ultima.txt").read_text(encoding="utf-8").strip() / "aluno/mapa.json").read_text(encoding="utf-8"))
        assert cod == 0 and any(e["nome"] == "Título indisponível" for e in ms["elementos"]), out
        cod, out = qa(projeto, "explorar", "home", "--perfil", "aluno", "--simular", "GET /api/nada-disso=500")
        assert "simulou /api/nada-disso (0x)" in out, out
        ult = sim / (sim / "ultima.txt").read_text(encoding="utf-8").strip() / "aluno/mapa.md"
        assert "não casou com nenhuma requisição" in ult.read_text(encoding="utf-8")
        cod, out = qa(projeto, "explorar", "home", "--simular", "GET x=talvez")
        assert cod == 2 and "remover:" in out, out

        # página que sai do site (login de outro host): falha clara, sem mapa
        cod, out = qa(projeto, "explorar", "fora", "--perfil", "aluno")
        assert cod == 1 and "saiu do site: localhost" in out, out
        # falha em todos os perfis não apaga o índice do último mapa bom
        indice_antes = (raiz / "MAPA.md").read_text(encoding="utf-8")
        cod, out = qa(projeto, "explorar", "home", "--perfil", "aluno", "--rota", "/vai-pra-fora.html")
        assert cod == 1 and "último mapa bom continua" in out, out
        assert (raiz / "MAPA.md").read_text(encoding="utf-8") == indice_antes
    finally:
        site.shutdown()


# ---------------------------------------------------------------- validade da sessão (0.6.1)

def test_normalizar_expira():
    import time as _t
    from qa_engine.executar import normalizar_expira
    agora_s = _t.time()
    assert normalizar_expira(agora_s + 3600) == pytest.approx((agora_s + 3600) * 1000)   # segundos (exp de JWT)
    assert normalizar_expira((agora_s + 3600) * 1000) == pytest.approx((agora_s + 3600) * 1000)  # ms
    assert normalizar_expira(str(int(agora_s + 60))) == pytest.approx(int(agora_s + 60) * 1000)
    assert normalizar_expira("2030-01-01T00:00:00Z") == pytest.approx(1893456000000)
    assert normalizar_expira(None) is None and normalizar_expira("lixo") is None and normalizar_expira(0) is None


def test_sessao_com_validade_em_segundos(tmp_path):
    import time as _t
    from qa_engine import executar as ex
    cfg = _cfg(tmp_path)
    (tmp_path / ".auth").mkdir()
    (tmp_path / ".auth/aluno.json").write_text(json.dumps({"qa_expira_em": int(_t.time()) + 3600}), encoding="utf-8")
    assert ex.sessao_valida(cfg, "aluno")
    (tmp_path / ".auth/aluno.json").write_text(json.dumps({"qa_expira_em": int(_t.time()) - 10}), encoding="utf-8")
    assert not ex.sessao_valida(cfg, "aluno")


def test_erro_do_log(tmp_path):
    log = tmp_path / "explorar.log"
    log.write_text("$ node cli.js test\nError: browserType.launch: Executable doesn't exist at C:\\x\\chrome.exe\n", encoding="utf-8")
    assert "qa setup" in xp.erro_do_log(log)
    log.write_text("$ a\nError: velho\n$ b\nTypeError: x is not iterable para fulano@exemplo-falso.test\n", encoding="utf-8")
    assert xp.erro_do_log(log) == "TypeError: x is not iterable para <email>"
    assert "não gravou" in xp.erro_do_log(tmp_path / "nao-existe.log")


def test_navegador(tmp_path, monkeypatch):
    from qa_engine.config import ErroConfig as EC, validar_canal
    from qa_engine import executar as ex
    assert validar_canal("") == "auto" and validar_canal("Headless") == "headless" and validar_canal("msedge") == "msedge"
    with pytest.raises(EC, match="inválido"):
        validar_canal("firefoxx")
    cfg = _cfg(tmp_path)
    for canal, teste, explorar in (("auto", "", "auto"), ("headless", "", "headless"), ("chromium", "chromium", "chromium"),
                                   ("msedge", "msedge", "msedge")):
        cfg.canal = canal
        assert json.loads(ex._qa_run(cfg, "testes", cfg.perfis, tmp_path))["canal"] == teste
        assert json.loads(ex._qa_run(cfg, "explorar", cfg.perfis, tmp_path))["canal"] == explorar
    # --navegador sobrepõe o qa.config.yaml só nesta execução
    from qa_engine.cli import montar_parser
    a = montar_parser().parse_args(["explorar", "home", "--navegador", "headless"])
    assert a.navegador == "headless"


def test_app_terceiro_e_cancelada():
    assert pm.dominio_base("dev.app.faculdade.br") == "faculdade.br" and pm.dominio_base("api.empresa.com.br") == "empresa.com.br"
    assert pm.dominio_base("browser-intake-datadoghq.com") == "browser-intake-datadoghq.com"
    base = "https://dev.app.exemplo.edu.br"
    assert pm.do_app("https://api.nonprod.exemplo.edu.br", base)
    assert not pm.do_app("https://login.microsoftonline.com", base)
    assert pm.do_app("https://gateway.outra.com", base, ["*.outra.com"]) and pm.do_app("https://outra.com", base, ["*.outra.com"])
    eps = pm.endpoints([
        {"metodo": "POST", "url": "https://rum.terceiro.com/api/v2/rum", "status": 202, "falha": "net::ERR_ABORTED"},
        {"metodo": "GET", "url": "https://dev.app.exemplo.edu.br/", "falha": "net::ERR_CONNECTION_RESET"},
    ])
    por = {e["caminho"]: e for e in eps}
    assert not por["/api/v2/rum"]["com_erro"]   # cancelado pelo navegador com status: não é erro
    assert por["/"]["com_erro"]                 # falha de rede de verdade continua


def test_ler_simulacao():
    assert xp.ler_simulacao("GET profiles/inventory=500") == {"metodo": "GET", "contem": "profiles/inventory", "status": 500}
    assert xp.ler_simulacao("patch profile/active=503")["metodo"] == "PATCH"
    assert xp.ler_simulacao("profiles=remover:label, name") == {"metodo": "*", "contem": "profiles", "remover": ["label", "name"]}
    for ruim in ("GET x", "GET =500", "GET x=999", "GET x=remover:"):
        with pytest.raises(ErroConfig):
            xp.ler_simulacao(ruim)
