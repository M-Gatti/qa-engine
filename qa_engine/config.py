"""Leitura do qa.config.yaml e do .env. Nunca imprime valor de variável."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ARQUIVO_CONFIG = "qa.config.yaml"


class ErroConfig(Exception):
    pass


# navegador.canal / QA_CANAL / --navegador
#   auto      o explorador usa o Chromium completo se estiver instalado, senão o headless shell (padrão)
#   chromium  Chromium completo (o mesmo do --headed), em modo sem janela
#   headless  Chromium headless shell (o padrão do Playwright: mais leve e rápido)
#   chrome / msedge   navegador instalado no PC (não precisa de download)
NAVEGADORES = ("auto", "chromium", "headless", "chrome", "msedge")


def validar_canal(valor: str) -> str:
    v = (valor or "").strip().lower()
    if not v:
        return "auto"
    if v not in NAVEGADORES and not v.startswith(("chrome-", "msedge-")):
        raise ErroConfig(f"navegador '{valor}' inválido: use {', '.join(NAVEGADORES)}")
    return v


@dataclass
class Perfil:
    nome: str
    usuario_env: str | None = None
    senha_env: str | None = None
    sessao: str = ""                     # arquivo de sessão (perfis que dividem a mesma conta)
    env: dict = field(default_factory=dict)  # variáveis extras só deste perfil
    nota: str = ""                       # o que a conta tem de especial (papel, permissão); sem dado sensível

    def __post_init__(self):
        self.sessao = self.sessao or self.nome


@dataclass
class Config:
    raiz: Path
    projeto: str
    base_url: str
    perfis: list[Perfil]
    pasta_testes: str = "testes"
    saida: str = "saida"
    sessao_validade_horas: float = 8
    canal: str = ""
    video: str = "webm"
    # vídeo de evidência legível: ritmo das ações, pausa no estado final (com print) e legenda do caso
    evidencia_ritmo_ms: int = 300
    evidencia_pausa_final_ms: int = 2500
    evidencia_legenda: bool = True
    pasta_manual: str = "evidencias-manuais"
    ado: dict = field(default_factory=dict)
    env: dict = field(default_factory=dict)
    playwright_config: str = "qa.playwright.config.ts"
    pasta_sessoes: str = ".auth"
    tentativas: int = 0
    limite_execucao_s: float = 1800  # por perfil
    login: dict = field(default_factory=dict)  # {comando, env, renovar_env} para login próprio do projeto
    massa: dict = field(default_factory=dict)  # {comando, env, limite_s}: gera a massa antes de executar
    explorar: dict = field(default_factory=dict)  # {pasta, fechar, telas: {<tela>: {rota, estados}}}: qa explorar

    # caminhos
    @property
    def dir_saida(self) -> Path:
        return self.raiz / self.saida

    @property
    def dir_auth(self) -> Path:
        return self.raiz / self.pasta_sessoes

    def dir_pbi(self, pbi: str) -> Path:
        return self.dir_saida / pbi

    def perfil(self, nome: str) -> Perfil:
        for p in self.perfis:
            if p.nome == nome:
                return p
        raise ErroConfig(f"perfil '{nome}' não existe no {ARQUIVO_CONFIG} ({', '.join(x.nome for x in self.perfis)})")

    def escolher_perfis(self, filtro: str | None) -> list[Perfil]:
        if not filtro:
            return list(self.perfis)
        return [self.perfil(n.strip()) for n in filtro.split(",") if n.strip()]

    def ambiente(self) -> dict:
        """Ambiente do processo filho: sistema + .env (o .env não sobrescreve o que já está definido)."""
        amb = dict(self.env)
        amb.update(os.environ)
        return amb


def ler_env(caminho: Path) -> dict:
    """Parser simples de .env: CHAVE=valor, # comentário, aspas opcionais."""
    dados: dict[str, str] = {}
    if not caminho.exists():
        return dados
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        if linha.startswith("export "):
            linha = linha[7:]
        chave, valor = linha.split("=", 1)
        valor = valor.strip()
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "'\"":
            valor = valor[1:-1]
        dados[chave.strip()] = valor
    return dados


def achar_raiz(inicio: Path | None = None) -> Path:
    atual = (inicio or Path.cwd()).resolve()
    for p in [atual, *atual.parents]:
        if (p / ARQUIVO_CONFIG).exists():
            return p
    raise ErroConfig(f"não achei {ARQUIVO_CONFIG} nesta pasta nem acima. Rode 'qa setup' na raiz do projeto.")


def carregar(raiz: Path | None = None) -> Config:
    raiz = raiz or achar_raiz()
    bruto = yaml.safe_load((raiz / ARQUIVO_CONFIG).read_text(encoding="utf-8")) or {}
    env = ler_env(raiz / ".env")
    amb = dict(env)
    amb.update(os.environ)

    base_url = bruto.get("base_url") or ""
    if not base_url and bruto.get("base_url_env"):
        base_url = amb.get(bruto["base_url_env"], "")
    if not base_url:
        raise ErroConfig("base_url vazia: defina base_url ou base_url_env (com a variável no .env)")

    perfis_brutos = bruto.get("perfis") or []
    if not perfis_brutos:
        raise ErroConfig("nenhum perfil em 'perfis'")
    perfis = []
    for item in perfis_brutos:
        if isinstance(item, str):
            perfis.append(Perfil(nome=item))
        else:
            perfis.append(Perfil(nome=item["nome"], usuario_env=item.get("usuario_env"), senha_env=item.get("senha_env"),
                                 sessao=str(item.get("sessao") or ""),
                                 env={str(k): str(v) for k, v in (item.get("env") or {}).items()},
                                 nota=str(item.get("nota") or "")))
    nomes = [p.nome for p in perfis]
    if len(set(nomes)) != len(nomes):
        raise ErroConfig("perfis com nome repetido")

    nav = bruto.get("navegador") or {}
    evid = bruto.get("evidencias") or {}
    return Config(
        raiz=raiz,
        projeto=str(bruto.get("projeto") or raiz.name),
        base_url=base_url.rstrip("/"),
        perfis=perfis,
        pasta_testes=bruto.get("pasta_testes", "testes"),
        saida=bruto.get("saida", "saida"),
        sessao_validade_horas=float(bruto.get("sessao_validade_horas", 8)),
        canal=validar_canal(os.environ.get("QA_CANAL") or nav.get("canal", "") or ""),
        video=evid.get("video", "webm"),
        evidencia_ritmo_ms=int(evid.get("ritmo_ms", 300)),
        evidencia_pausa_final_ms=int(evid.get("pausa_final_ms", 2500)),
        evidencia_legenda=bool(evid.get("legenda", True)),
        pasta_manual=evid.get("pasta_manual", "evidencias-manuais"),
        ado=bruto.get("ado") or {},
        env=env,
        playwright_config=bruto.get("playwright_config", "qa.playwright.config.ts"),
        pasta_sessoes=bruto.get("pasta_sessoes", ".auth"),
        tentativas=int(bruto.get("tentativas", 0)),
        limite_execucao_s=float(bruto.get("limite_execucao_s", 1800)),
        login=bruto.get("login") or {},
        massa=bruto.get("massa") or {},
        explorar=bruto.get("explorar") or {},
    )


def variaveis_exigidas(cfg: Config) -> list[str]:
    nomes = []
    for p in cfg.perfis:
        nomes += [n for n in (p.usuario_env, p.senha_env) if n]
    pat = (cfg.ado or {}).get("pat_env")
    if pat:
        nomes.append(pat)
    return nomes
