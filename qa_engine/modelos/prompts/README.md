# Prompts-padrão (qa-engine)

O fluxo completo (quem faz cada etapa e o custo) está no docs/fluxo-pbi.md do qa-engine.
As regras que valem em todo chat estão em .cursor/rules/qa-motor.mdc e em .qa/REGRAS.md. Cada prompt manda ler o .qa/REGRAS.md primeiro, porque a regra do Cursor só carrega quando o chat está aberto na pasta do harness.

Uso: chat novo por etapa, digitando só `@.qa/prompts/<arquivo> PBI <número>`.
Ligue no chat apenas o MCP que a etapa pede; desligue ao terminar.

| Etapa | Prompt | Modelo | MCP |
|---|---|---|---|
| 1. PBI → casos (leitura conjunta CA×RGN) e dúvidas | 1-pbi.md | Grok 4.7 High | Azure DevOps ou contexto-board |
| 2. Testes, rodar e corrigir (até 2 rodadas) | 2-testes.md | Fast (Medium) | nenhum |
| 2b. Casos e testes a partir do mapa | 6-mapa-para-testes.md | Fast (Medium) | nenhum |
| Plano e anexo | 5-aprovar-plano.md (ou os botões, 0%) | Fast (Low) | nenhum |

Sem IA, antes: `qa perfis` e `qa novo <pbi> --perfis a,b,c` (mesmos casos para todos; o esperado por perfil fica em ESPERADO no spec). Tela nova: `qa explorar <tela>`.
Sem IA, depois: `qa rodar <pbi>`, `qa plano`, `qa aplicar`. Ao fechar: `qa custo <pbi> <prompts> <tokens> <minutos>` (meta: 2 prompts).
