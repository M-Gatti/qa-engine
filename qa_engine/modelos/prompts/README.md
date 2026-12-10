# Prompts-padrão (qa-engine)

O fluxo completo (quem faz cada etapa e o custo) está no docs/fluxo-pbi.md do qa-engine.
As regras que valem em todo chat estão em .cursor/rules/qa-motor.mdc e em .qa/REGRAS.md. Cada prompt manda ler o .qa/REGRAS.md primeiro, porque a regra do Cursor só carrega quando o chat está aberto na pasta do harness.

Uso: chat novo por etapa, digitando só `@.qa/prompts/<arquivo> PBI <número>`.
Ligue no chat apenas o MCP que a etapa pede; desligue ao terminar.

| Etapa | Prompt | Modelo | MCP | Alvo de gasto |
|---|---|---|---|---|
| 1. Ler a PBI e dúvidas | 1-ler-pbi.md | Grok 4.7 High | Azure DevOps ou contexto-board | 0,5% |
| 2. Casos de teste | 2-casos.md | Grok 4.7 High | contexto-board (se precisar) | 0,7% |
| 2b. Casos e testes a partir do mapa | 6-mapa-para-testes.md | Fast (Medium) | nenhum | 0,5% |
| 3. Testes web | 3-testes.md | Fast (Medium) | nenhum | 1,0% |
| 3b. Corrigir falha | 4-corrigir-falha.md | Fast (Medium) | nenhum | dentro da etapa 3 |
| 4. Plano e anexo | 5-aprovar-plano.md (ou os botões, 0%) | Fast (Low) | nenhum | 0,3% |

Antes da etapa 1: `qa perfis` (contas e sessões) e `qa novo <pbi>`, sem IA. Tela nova: `qa explorar <tela>` (sem IA) antes da etapa 2b.
Sem IA: `QA: rodar`, `QA: evidências`, `QA: plano`, `QA: aplicar` em Terminal > Run Task, ou os .bat em botoes/.
