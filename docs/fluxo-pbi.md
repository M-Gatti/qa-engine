# Fluxo por PBI

O caminho de toda PBI nova, do card à evidência anexada. A regra é simples: **o que é mecânico é
comando `qa` (zero token), o Cursor entra onde há julgamento sobre a PBI, e o Claude entra no motor**.

## Quem faz o quê

| Quem | Faz | Não faz |
|---|---|---|
| Você | aprova, roda os comandos (botões da Central ou terminal), decide | trabalho repetitivo à mão |
| Script (`qa`) | login, execução, evidência, plano com hash, anexo, registro, limpeza | julgamento |
| Cursor (IA do cliente) | lê a PBI, escreve casos e testes, corrige teste que falhou | rodar coisa que o `qa` roda; subir app local |
| Claude (fora do cliente) | motor, prompts, regras, diagnóstico de falha de ambiente ou do `qa` | ler caso, conta, build ou evidência do cliente |

## Etapas

| # | Etapa | Quem | Como | Custo |
|---|---|---|---|---|
| 0 | Preparar | você | `qa perfis` e `qa novo <pbi> --perfis a,b,c` (mesmos casos em todos os perfis; esperado por perfil em ESPERADO) | 0 |
| 0a | Baixar a PBI | você | `qa baixar <pbi>` antes do `qa novo`: o texto fica em `pbis/<pbi>.md` e o `qa novo` avisa se ela é quase igual a outra já baixada | 0 |
| 0b | Mapear a tela (tela nova ou que mudou) | você | `qa explorar <tela> --perfil <p>` (botão Explorar tela): elementos com locator, links, APIs, Postman | 0 |
| 1 | PBI → casos e dúvidas | Cursor + você | prompt `1-pbi.md`: leitura conjunta CA×RGN, cada caso cita CAs e RGNs; você responde "aprovado" | médio |
| 1b | Caso antigo, já publicado | você | `qa importar <pbi>` traz os casos ligados à PBI (só leitura) e segue para a etapa 2 | 0 |
| 2 | Testes | Cursor | prompt `2-testes.md`: escreve, roda e corrige até 2 rodadas (ou `6-mapa-para-testes.md` partindo do mapa) | médio |
| 4 | Rodar | você | `qa rodar <pbi>` (botão Rodar) | 0 |
| 5a | Falhou por elemento não encontrado | você | `qa explorar <tela>` e `qa sugerir <pbi>`: candidatos ou "pode ser bug"; só então o Cursor troca o locator | 0 |
| 5b | Falhou por ambiente ou pelo `qa` | Claude | Central > Ponte > Pacote para o Claude | baixo |
| 5c | É bug | você | `qa bug <arquivo.yaml>` (plano com hash, depois aprovar) | 0 |
| 6 | Evidência e anexo | você | botões Evidências, Plano e Aprovar (ou prompt `5-aprovar-plano.md`) | 0 |
| 6b | Casos no Test Plans | você | `qa casos <pbi>` mostra só os que passaram na última execução; com `--hash` publica, liga à PBI e guarda os IDs em `casos-ado.yaml` | 0 |
| 7 | Resultado no Test Plans | você | `qa registrar <pbi>` (plano com hash, depois aprovar) | 0 |
| 7a | Fechar | você | `qa fechar <pbi>`: comentário, estado e responsável da Task e da PBI (plano com hash) | 0 |
| 7b | Regressão | você | `qa promover <pbi>`: o que passou entra em `regressao.yaml` | 0 |
| 7c | Todo dia | agendador ou pipeline | `qa regressao`: separa falha nova de falha que já vinha | 0 |
| 8 | Custo | você | `qa custo <pbi> <prompts> <tokens> <minutos>`; `qa custo todas` mostra o histórico. Meta: 2 prompts, nenhuma mudança no motor | 0 |

**O que falta automatizar:** `qa cobertura` lista, por PBI, os casos do Test Plans sem teste.

**Pipeline:** [modelo para o Azure Pipelines](pipeline-azure.yml). O Azure mostra o `junit.xml` na aba Tests.

**Funcionalidade com várias PBIs** (ex.: uma tela que junta itens de PBIs diferentes): use a PBI principal
como pasta (`testes/<principal>/`), cite as outras no `PBI.md` e no nome de cada caso.

## Sinais de que saiu do trilho (pare e volte)

- O Cursor quer subir o app local, instalar dependência do app ou usar login mock.
- Apareceu um segundo `.env`, ou alguém pediu para colar senha ou token no chat.
- Teste criado fora da pasta de testes do harness (por exemplo, no repo do app).
- `npx playwright` ou `npx <pacote>@<versão>` no lugar do `qa`.
- `if` no teste para decidir o esperado: vira dois casos, com o perfil no `perfis.yaml`.
- Mais de duas tentativas de correção do mesmo erro.
- O Cursor abrindo o app para "descobrir" seletor: o seletor vem do `qa explorar`.

## Token: onde vai e como economizar

- Execução não gasta token: rodar 10 ou 1.000 casos custa o mesmo. Rode você, pelos botões.
- O gasto do Cursor está em ler e escrever. Chat novo por etapa, modelo pela tabela de `.qa/prompts/README.md`,
  e só a linha do erro quando algo falha.
- O Claude recebe o pacote da Central: resumo e erro, já sem e-mail, URL, token e caminho de usuário.
  Cada pacote e cada envio ficam no `ponte.md`, com tokens estimados por IA.
