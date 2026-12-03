Etapa 3: testes web da PBI informada.
Leia testes/<pbi>/PBI.md, os casos aprovados da PBI e, se existir, testes/<pbi>/gravacao.ts (gravado por mim no codegen: parta dele).
1. Escreva testes/<pbi>/<pbi>.spec.ts: um test por caso automatizável, nome "ID do caso + título", import de ../../.qa/motor/fixtures. Use verNaSecao/clicarVisivel/destacar de ../../.qa/motor/interacao para o vídeo ficar legível. Diferenças por perfil com a fixture "perfil".
2. Seletores por papel/rótulo/texto (getByRole, getByLabel); nada de XPath nem espera fixa, exceto pausaFinal.
3. Rode `qa executar <pbi>` uma vez e leia só o resumo.
4. Se falhar: siga @.qa/prompts/4-corrigir-falha.md (no máximo 2 rodadas). Se passar: diga "aprovado nos N perfis" e pare.
Não gere evidência nem plano.
