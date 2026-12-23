Antes de tudo: leia .qa/REGRAS.md (regras do motor) e siga. Vale mesmo com o chat aberto em outra pasta.
Etapa 2 de 2: casos aprovados → testes. Leia só casos.md, PBI.md, o <pbi>.spec.ts criado pelo `qa novo` e, se existirem, mapa/<tela>/MAPA.md (use os locators dele) e gravacao.ts.
1. No <pbi>.spec.ts: um test por caso automatizável, nome "ID + título" (o ID liga o teste ao Test Plans: não renumere); preencha ESPERADO com a tabela "Esperado por perfil"; sem if por perfil (use e.<chave>). Ajudas de vídeo: destacar, clicarVisivel, verNaSecao; pausaFinal no fim.
2. Seletores por papel/rótulo/texto; nada de XPath nem espera fixa.
3. Rode `qa executar <pbi>` e leia só o resumo. Passou: diga "aprovado nos N perfis" e pare.
4. Falhou (no máximo 2 rodadas): abra só o teste e o error-context.md dele em saida/<pbi>/<última>/test-results/. Erro do teste (seletor, espera, dado): corrija e rode `qa executar <pbi> --grep "<ID>"`, depois o completo. Possível bug do sistema: não mexa no teste, descreva em 3 linhas (esperado, obtido, perfil) e pare.
Não gere evidência nem plano.
