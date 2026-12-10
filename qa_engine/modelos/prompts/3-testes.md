Antes de tudo: leia .qa/REGRAS.md (regras do motor) e siga. Vale mesmo com o chat aberto em outra pasta.
Etapa 3: testes web da PBI informada.
Leia <pasta_testes>/<pbi>/PBI.md, os casos aprovados da PBI, o mapa/<tela>/MAPA.md da tela (se existir: use os locators dele) e, se existir, <pasta_testes>/<pbi>/gravacao.ts (gravado por mim no codegen: parta dele).
1. Escreva os testes em <pasta_testes>/<pbi>/ (pasta_testes vem do qa.config.yaml) seguindo o "Padrão de teste" da regra qa: um test por caso automatizável, nome "ID do caso + título", ajudas de vídeo legível (destacar, clicar visível, conferir dentro da seção).
   Caso que não vale para todos os perfis: registre em <pasta_testes>/<pbi>/perfis.yaml (perfis, ignorar, <perfil>: {so|exceto}).
   Sem if para decidir o esperado: comportamento que muda por perfil ou permissão vira caso separado. Se não souber qual perfil tem a permissão, rode qa perfis e, se a nota não disser, pergunte.
2. Seletores por papel/rótulo/texto (getByRole, getByLabel); nada de XPath nem espera fixa, exceto pausaFinal.
3. Rode `qa executar <pbi>` uma vez e leia só o resumo.
4. Se falhar: siga @.qa/prompts/4-corrigir-falha.md (no máximo 2 rodadas). Se passar: diga "aprovado nos N perfis" e pare.
Não gere evidência nem plano.
