# Prompts-padrão (qa-engine)

Uso: chat novo por etapa, digitando só `@.qa/prompts/<arquivo> PBI <número>`.
Ligue no chat apenas o MCP que a etapa pede; desligue ao terminar.

| Etapa | Prompt | Modelo | MCP | Alvo de gasto |
|---|---|---|---|---|
| 1. Ler a PBI e dúvidas | 1-ler-pbi.md | Grok 4.7 High | Azure DevOps ou contexto-board | 0,5% |
| 2. Casos de teste | 2-casos.md | Grok 4.7 High | contexto-board (se precisar) | 0,7% |
| 3. Testes web | 3-testes.md | Fast (Medium) | nenhum | 1,0% |
| 3b. Corrigir falha | 4-corrigir-falha.md | Fast (Medium) | nenhum | dentro da etapa 3 |
| 4. Plano e anexo | 5-aprovar-plano.md (ou os botões, 0%) | Fast (Low) | nenhum | 0,3% |

Sem IA: `QA: rodar`, `QA: evidências`, `QA: plano`, `QA: aplicar` em Terminal > Run Task, ou os .bat em botoes/.
