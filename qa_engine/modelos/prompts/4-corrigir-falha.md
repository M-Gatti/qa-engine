Antes de tudo: leia .qa/REGRAS.md (regras do motor) e siga. Vale mesmo com o chat aberto em outra pasta.
Corrigir falha de teste (máximo 2 rodadas no total).
1. Use só a linha "x [perfil] teste: erro" do resumo do qa executar.
2. Abra apenas o teste que falhou e o error-context.md dele em saida/<pbi>/<última>/test-results/ (não abra vídeos, traces nem o relatorio.json).
3. Decida: é erro do teste (seletor, espera, dado) ou possível bug do sistema? Se for bug, NÃO altere o teste: me descreva em 3 linhas (esperado, obtido, perfil) e pare.
4. Se for do teste, corrija e rode `qa executar <pbi> --grep "<ID do caso>"`. Passou: rode `qa executar <pbi>` completo uma vez.
5. Depois da 2ª rodada sem sucesso, pare e me mostre o erro.
