# qa-engine

[![testes](https://github.com/M-Gatti/qa-engine/actions/workflows/testes.yml/badge.svg)](https://github.com/M-Gatti/qa-engine/actions/workflows/testes.yml)

> Projeto de portfólio de [Marcus Gatti](https://github.com/M-Gatti), QA. Nasceu de um problema real: em times que usam IA para testar, o agente gasta orçamento fazendo passo a passo o que um script faria (rodar, gerar evidência, anexar). Aqui o script executa e a IA só escreve casos e testes. Demonstrado num site fictício, sem dado de nenhum cliente.

**In English:** a QA engine with one command per step. Scripts run the tests, record video and PDF evidence and attach it to Azure DevOps; AI only writes test cases and tests, and a person approves. It runs every day on GitHub Actions against practice sites (TodoMVC and a local copy of OWASP Juice Shop), with a [public dashboard](https://m-gatti.github.io/qa-engine/). Part of [Marcus Gatti's QA portfolio](https://m-gatti.github.io/qa-portfolio/).

Motor de QA com um comando por etapa. Ele roda os testes, gera a evidência e anexa no Azure DevOps sem IA no meio, e imprime só um resumo curto. A IA (Cursor, Claude, outra) entra para escrever casos e testes, não para executar passo a passo.

```
qa perfis           perfis, contas (só o nome da variável) e sessões; nunca mostra valor
qa explorar <tela>  mapa da tela: elementos com locator conferido, links, estados, APIs, erros e coleção do Postman
qa login            sessão por perfil (cookies + localStorage + sessionStorage), reaproveitada por 8h
qa novo <pbi>       cria testes/<pbi>/ com o modelo
qa rodar <pbi>      executar + evidências
qa executar <pbi>   roda os testes da PBI em todos os perfis (um projeto do Playwright por perfil), com uma linha por caso na tela
qa evidencias <pbi> 1 vídeo por perfil + vídeos manuais do mobile + PDF de resumo
qa plano <pbi> --task <id>     o que vai ser anexado na Task de QA, com hash
qa aplicar <pbi> --hash <h>    anexa só se o hash bater e lê a Task de volta para conferir
qa status <pbi>     estado da PBI sem rodar nada (com instáveis e falhas recorrentes)
qa sugerir <pbi>    elemento não encontrado: o que mudou na tela, pelos mapas do explorar (só mostra)
qa resumo [--dias N]           o período em até 15 linhas: execuções, falhas por tipo, instáveis
qa limpar <pbi> --task <id>    plano para apagar do PC o que já está anexado na Task (e --hash para apagar)
qa baixar <pbi>...  texto da PBI em pbis/<pbi>.md (só leitura no Azure; apaga sozinho o que passou da validade)
qa bug <arquivo>    cria o bug no formato do time, com imagem e anexos (mostra o plano; --hash para criar)
qa fechar <pbi>     comentário, estado e responsável da Task de QA e da PBI (mostra o plano; --hash para gravar)
qa casos <pbi>      casos que passaram na última execução para o Test Plans (e --hash para publicar)
qa importar <pbi>   casos que já estão no Test Plans para automatizar (só leitura no Azure)
qa registrar <pbi>             plano do resultado no Test Plans (e --hash para registrar e conferir)
qa revisao <pbi>               rascunho da IA × casos aprovados: o que o QA manteve, ajustou, descartou ou acrescentou
qa rodar <pbi> --com-massa     gera a massa do projeto antes de executar
qa setup            confere o ambiente e copia os modelos para o projeto
```

Código de saída: `0` ok, `1` falha de teste ou de etapa, `2` trava ou configuração. Detalhe sempre em arquivo, em `saida/<pbi>/`.

Specs: `0015`, `0016`, `0017`, `0023` e `0024` (repositório pessoal de specs). Versão 0.6.

No Windows, o Playwright é chamado pelo Node (`node_modules/@playwright/test/cli.js`), sem `npx` nem `cmd.exe`, para que filtros como `--grep-invert "A|B"` cheguem inteiros.

## Quem decide o quê

| Etapa | Script (sem IA) | IA | QA |
|---|---|---|---|
| Ler a PBI e levantar dúvidas | | propõe dúvidas e riscos | decide o que perguntar ao PO |
| Casos de teste | `qa revisao` compara rascunho e aprovado | escreve o rascunho (`casos-ia.md`) | aprova, ajusta, descarta ou acrescenta (`casos.md`) |
| Testes automatizados | | escreve o código dos testes | revisa e decide o que vira teste automatizado |
| Execução e evidências | `qa rodar`: roda, grava vídeo e PDF | | confere o resultado |
| Anexar e registrar | `qa plano` / `qa aplicar` / `qa registrar`, com hash | | aprova o plano antes de gravar |

O rascunho da IA fica guardado e não pode ser editado depois do registro (o `qa revisao` para com código 2 se ele mudar). As suítes da rotina diária são anteriores a esse registro, então o painel mostra "rascunho da IA não registrado" para elas. Spec `0022`.

## Instalação (Windows, PowerShell, na pasta do projeto de testes)

```powershell
python -m venv .venv
.venv\Scripts\pip install git+https://github.com/M-Gatti/qa-engine@main   # ou, com o código no PC: pip install -e C:\caminho\qa-engine
.venv\Scripts\qa setup
```

O `qa setup` instala o `@playwright/test` e o navegador no projeto e cria o que falta, sem sobrescrever nada que já existe:

| Arquivo | De quem é |
|---|---|
| `.qa/` (motor TS, prompts) | do motor: atualizado a cada `qa setup` |
| `qa.config.yaml`, `login/login.setup.ts`, `playwright.config.ts` | do projeto: criados uma vez |
| `.vscode/tasks.json`, `botoes/*.bat` | botões |
| `.cursor/rules/qa.mdc`, `.cursorignore` | regra do Cursor e o que ele não lê |

Depois: copie `.env.exemplo` para `.env`, preencha, ajuste `qa.config.yaml` e o `login/login.setup.ts`, e rode `qa setup --checar`.

## Botões

No Cursor/VS Code: **Terminal > Run Task > QA: rodar** (pede a PBI). Fora dele: duplo clique em `botoes\qa-executar.bat`. Os dois chamam `.venv\Scripts\qa.exe`.

## Versões

Cada versão nova (pyproject.toml) com os testes verdes no `main` vira uma release `v<versão>` com o wheel anexado
(`.github/workflows/release.yml`). O botão **Instalar / atualizar qa** da Central QA baixa a última release e instala.

## Fluxo por PBI

O passo a passo de toda PBI, com quem faz cada etapa (você, script, Cursor ou Claude) e o custo de cada uma,
está em [docs/fluxo-pbi.md](docs/fluxo-pbi.md). As regras que o Cursor segue em todo chat ficam em
`.cursor/rules/qa-motor.mdc`, que o `qa setup` atualiza a cada versão.

## Regressão

PBI fechada e aprovada: `qa promover <pbi>` põe os casos que passaram em `<pasta_testes>/regressao.yaml`. `qa regressao`
roda a lista, compara com a rodada anterior e separa falha nova de falha que já vinha. Caso promovido que não rodou conta
como falha. Nada é gravado no Azure. `qa cobertura` lista os casos do Test Plans que ainda não têm teste.

## Quando a tela muda (qa sugerir)

Falhou com "elemento não encontrado"? `qa explorar <tela>` faz o mapa novo e `qa sugerir <pbi>` compara com o mapa em
que o elemento ainda existia: mostra até 3 candidatos e o que mudou em cada um, ou avisa que o elemento sumiu e pode
ser bug. Ele nunca troca o locator nem repete o teste: texto errado num botão é bug, e o conserto automático passaria
por cima. Quem já estava na tela antes não vira candidato.

`qa executar` e `qa status` listam também o que ficou **não conferido**: casos sem teste, casos que não rodaram,
perfis de fora e testes pulados.

## Mapa de tela (qa explorar)

Antes de escrever casos e testes de uma tela, o `qa explorar` levanta o que ela tem, sem IA e sem adivinhar seletor:

```
qa explorar home --perfil aluno,docente --visitar-links
```

- abre a rota com a sessão de cada perfil (renova se venceu; se cair fora do site, para com "saiu do site");
- fecha tour/onboarding pelos nomes em `explorar.fechar` e registra a sobreposição como estado;
- rola até o fim (página ou contêiner com rolagem própria), com print por trecho, e pega o que carrega tarde;
- lista os elementos interativos por seção com um **locator conferido no navegador** (test id → papel+nome →
  rótulo → placeholder → texto → css), marcado único ou ambíguo, e o snapshot de acessibilidade (`aria.yml`);
- abre os estados declarados (ex.: o tour pelo banner) e, com `--visitar-links`, cada link interno só por
  navegação (nunca "sair"/"logout", nunca clica em botão nem envia formulário);
- grava as chamadas de API (método, caminho, status, tempo, forma da resposta) e gera
  `api/colecao.postman.json` + `api/ambiente.postman.json`, com um teste por requisição;
- aponta achados: API com erro, erro no console, link quebrado, clicável sem papel, imagem sem alt.
- separa as APIs do app (mesmo domínio do `base_url` ou `explorar.hosts_app`) das de terceiros (telemetria,
  login, CDN): terceiros ficam numa lista à parte, fora dos achados e da coleção; envio cancelado pelo navegador não é erro.

Falha simulada: `--simular "GET profiles/inventory=500"` ou `--simular "GET x=remover:label,displayName"`
(repetível) força a resposta só no navegador do explorador, sem tocar o servidor. O mapa sai em
`mapa/<tela>-simulado/`, com a seção "Falha simulada" e as mensagens de aviso/erro visíveis na tela: é como
descobrir o texto esperado de um caso de erro (CA de indisponibilidade) antes de escrever o teste.

Navegador: `--navegador auto|chromium|headless|chrome|msedge` (ou `navegador.canal` no `qa.config.yaml`).
`auto` usa o Chromium completo se ele estiver instalado, senão o headless shell; `headless` é o mais leve;
`msedge` usa o Edge do Windows, sem download. Vale também para `qa login`, `qa executar` e `qa rodar`.

Saída em `mapa/<tela>/`: `MAPA.md` (resumo por perfil, diferenças entre perfis, mudanças desde a última
execução) e uma pasta por execução (ficam as 5 últimas). Credencial e dado pessoal saem antes de gravar
(no navegador e de novo em Python): cabeçalho e parâmetro sensível viram variável (`{{token}}`), e com
`--com-valores` os exemplos saem mascarados. O Cursor lê só o `MAPA.md` (prompt `6-mapa-para-testes.md`).

```yaml
explorar:
  fechar: [Pular]
  telas:
    home:
      rota: /
      estados:
        - {nome: tour, clicar: Conhecer o portal}
```

## Testes de uma PBI

```ts
// testes/<pbi>/<pbi>.spec.ts
import { test, expect } from '../../.qa/motor/fixtures';        // restaura a sessão e dá "perfil"
import { verNaSecao, clicarVisivel } from '../../.qa/motor/interacao';

test('CT-01 Agenda mostra a aula de hoje', async ({ page, perfil }) => {
  await page.goto('/agenda');
  await verNaSecao(page.getByRole('region', { name: 'Hoje' }), 'Aula');
});
```

Vídeos manuais (App Live) vão em `evidencias-manuais/<pbi>/` e entram no PDF e no plano.

## Projeto que já tem Playwright

O qa-engine não mexe no que existe: o config dele é `qa.playwright.config.ts`, e o `qa.config.yaml` aponta para o resto.

```yaml
pasta_testes: e2e/web            # testes da PBI em e2e/web/<pbi>/
pasta_editor: ".."                  # pasta aberta no Cursor (tasks.json, regra, .cursorignore vão para lá)
tentativas: 2
login:                              # usa o login do projeto em vez de login/login.setup.ts
  comando: npx playwright test -c playwright.config.ts --project setup
  env: {PERFIL_ATIVO: "{sessao}"}
  renovar_env: {RENOVAR_SESSAO: "1"}
perfis:
  - nome: gestor-vendas     # dois perfis, uma conta: um login só
    sessao: gestor
    env: {PERFIL_ATIVO: gestor-vendas}   # variável só deste perfil
```

Casos que não valem para todos os perfis: `<pasta_testes>/<pbi>/perfis.yaml`.

```yaml
perfis: [cliente, gestor-vendas]   # perfis desta PBI
ignorar: [CT-10]                            # manual
cliente: {exceto: [CT-09]}
gestor-vendas: {so: [CT-01, CT-09]}
```

Cada perfil roda num processo próprio do Playwright; os relatórios são juntados em `saida/<pbi>/<execução>/relatorio.json`. Se o login grava a validade real (`salvarSessao(page, perfil, expiraEm)`), o `qa` usa ela no lugar da idade do arquivo.

## Resultado no Test Plans

`qa registrar <pbi>` monta, a partir da última execução, um resultado por caso de teste do Azure DevOps: o ID vem do título do teste (`CT-01 ...`) e o caso do ADO de `<pasta_testes>/<pbi>/casos-ado.yaml` (`CT-01: 5001`) ou dos arquivos de casos do projeto. Failed se falhou em algum perfil; Passed se passou em todos, com o PDF e os prints do caso anexados. Passed sem evidência, caso sem mapa, sem ponto no plano ou com ponto ambíguo ficam de fora e aparecem no plano. Só o plano configurado em `ado.test_plans.plano_id` é lido e gravado; `--hash` registra, finaliza a Test Run e lê de volta resultado e anexos.

## Bug e fechamento

O formato fica em `ado.bug` e `ado.fechar` no `qa.config.yaml` (exemplos comentados no modelo). O arquivo do bug:

```yaml
pbi: 200
titulo: Lista não mostra o total
fluxo: Entrar > Home
atual: O total não aparece.
esperado: O total aparece no fim da lista (CA001).
imagem: saida/200/evidencias/lista.png     # opcional; entra na seção "imagem"
anexos: [saida/200/evidencias/*aluno*.webm] # opcional; o curinga precisa achar um arquivo só
relacionadas: [201]                        # opcional
```

`qa bug bugs/lista.yaml` mostra o bug pronto e os que a PBI já tem, e pede ao Azure para validar os campos sem gravar. Área e sprint vêm da PBI. Um arquivo cria um bug só.

`qa fechar <pbi>` lê o comentário de `<pasta_testes>/<pbi>/comentario.md`, muda a Task de QA e depois a PBI. Sem evidência na Task ou com estado que não existe no quadro, nada é gravado; se a Task falhar, a PBI não muda. O mesmo comentário não sai duas vezes.

## Massa antes da execução

Casos que dependem de dado (eventos num dia, por exemplo) ficam estáveis quando a massa é criada a cada execução. Com `massa.comando` no `qa.config.yaml`, `qa rodar <pbi> --com-massa` roda o comando antes, com `QA_PBI`, `QA_PERFIS` e `QA_MASSA_SAIDA`; se ele não gravar o json, nada é executado.

## Login Microsoft genérico

`.qa/motor/login-microsoft.ts` (`entrarMicrosoft`) olha a tela e faz o passo que couber até o app dizer que chegou: escolher conta, e-mail, senha, pular cadastro do Authenticator, "continuar conectado"; com MFA por aprovação, espera a pessoa aprovar (`qa login --headed`). Passos próprios do app entram em `extras`. Testado numa tela fictícia da demo (`MS-1`).

## Análise das falhas

Cada falha sai com o tipo provável, tirado da mensagem de erro: `elemento não encontrado`, `asserção`, `tempo esgotado`, `sessão/login`, `rede/servidor`, `massa/dados` ou `outro`. Toda execução grava `saida/<pbi>/historico.jsonl`; com ele o `qa` aponta:

- **instáveis:** passaram e falharam nas últimas 5 execuções, ou passaram só na repetição (o `retries` do Playwright esconderia);
- **falham sempre:** falharam nas últimas 3 execuções seguidas, com o tipo mais comum.

## Limpeza com prova (retenção mínima)

`qa limpar <pbi> --task <id>` só lê a Task e lista o que pode sair do PC: arquivo cujo nome e tamanho batem com um anexo, e pasta de execução cujas evidências (carimbo no nome) já estão na Task. A última execução fica. `qa limpar <pbi> --hash <h>` apaga só se nada mudou. Nunca toca `.auth`, `.env`, testes, casos, config nem o Azure DevOps.

## Rotina diária e painel

O workflow `rotina-diaria` roda todo dia às 06:17 (Brasília), com o próprio `qa`, duas suítes em sites feitos para prática de testes:

| Suíte | Alvo | O que cobre |
|---|---|---|
| TODO-1 | [TodoMVC público do Playwright](https://demo.playwright.dev/todomvc) | criar e contar tarefas, concluir e filtrar, tarefa vazia |
| LOJA-1 | [OWASP Juice Shop](https://github.com/juice-shop/juice-shop) (licença MIT), numa cópia subida em Docker dentro da própria Action | cadastro e login, senha errada, busca, carrinho, checkout até a confirmação e API de produtos |

O Juice Shop roda numa cópia local para não pesar em site de ninguém e não depender do site público. Se a cópia não subir, a suíte aparece como **indisponível** (cinza) e não conta como falha. A massa é criada pelo próprio teste (uma conta nova por caso); o cartão usado no checkout é o número de teste 4111 1111 1111 1111, aceito só pela loja de treino.

O histórico fica na branch `dados` (90 dias linha a linha, o resto resumido por semana) e o painel é publicado no GitHub Pages: https://m-gatti.github.io/qa-engine/ (estado de hoje, falha nova, instáveis, aprovação e tendência de 30 dias, evidências por suíte, falhas por tipo). O mesmo painel gera `resumo.json`, que o portfólio lê.

O passo a passo está em `.github/scripts/rotina.sh`; o workflow `rotina-pr` roda o mesmo script em todo PR que mexe no motor, nas suítes ou nos workflows, sem publicar, e guarda o painel montado como artefato.

As fontes do painel (Source Serif 4, IBM Plex Sans, JetBrains Mono) ficam em `.github/scripts/fontes/`, todas sob a SIL Open Font License.

## Travas

| Trava | Onde |
|---|---|
| Só GET, POST e PATCH; só o host, a organização e o projeto do config; só o work item do plano | `ado.AdoCliente` |
| Token só por variável de ambiente; fora de `repr` e log | `ado.AdoCliente` |
| Só anexa em work item do tipo configurado (`Task`) e com o prefixo de título configurado (`[QA]`); bloqueia arquivo acima do limite e plano vazio | `plano.montar` |
| Atualização da Task com `test /rev`: se alguém mexeu na Task depois da leitura, nada é gravado | `ado.ligar_anexos` |
| `aplicar` refaz o plano do disco e da Task: hash diferente, arquivo trocado ou plano já aplicado param tudo | `plano.aplicar` |
| Leitura de volta: anexo que não aparece na Task, ou com tamanho diferente, vira DIVERGÊNCIA e código 1 | `plano.aplicar` |
| `qa bug` e `qa fechar` só gravam com o hash do plano mostrado, e refazem o plano antes | `bug.aplicar`, `fechar.aplicar` |
| Texto que cita palavra de `ado.nao_citar` não vai para o Azure | `plano.cita_ferramenta` |
| Nenhum valor de projeto (organização, plano, URL, estado, perfil) no código | `tests/test_baixar_bug_fechar.py` |
| Execução com falha: evidência com `_REPROVADO` no nome e no PDF; o plano avisa | `evidencias.gerar` |

## Demo (sem dado real)

`demo/site` é um portal fictício com login por perfil e sessão só no sessionStorage; `demo/fake_ado.py` é um Azure DevOps falso.

```bash
python -m http.server 8765 --directory demo/site &   # site
python demo/fake_ado.py &                            # ADO falso na 8766
cp -r demo/projeto /tmp/demo && cp demo/projeto/env.demo /tmp/demo/.env && cd /tmp/demo
qa setup && qa login && qa rodar DEMO-1 && qa plano DEMO-1 --task 101
```

## Prova do zero

O job `do-zero`, em todo PR, instala o wheel num ambiente limpo e leva uma pasta vazia do `qa setup` até a regressão, contra uma
cópia local do OWASP Juice Shop e o Azure falso: baixar, novo, login, rodar, anexar, Test Plans, fechar, promover, regressão e bug.
O projeto usado está em `demo/do-zero` e serve de exemplo: configuração, login, casos e testes, sem script.
Perto do fim, `demo/loja_com_defeito.py` planta um defeito na resposta da loja, e a regressão tem de acusar só o caso afetado.

## Testes

```bash
pip install -e ".[dev]"
python -m pytest -q          # 39 testes sem navegador + 1 ponta a ponta na demo
```

Sem o Chromium do Playwright, use o Chrome instalado: `QA_CANAL=chrome`.

## A confirmar antes do primeiro uso real
- Limite de tamanho de anexo da organização (as rotas de anexo e de atualização da API 7.1 batem com um script que já rodou em produção).
- Validade real da sessão do sistema (ajuste `sessao_validade_horas`).
