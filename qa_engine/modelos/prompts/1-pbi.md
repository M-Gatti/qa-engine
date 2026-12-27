Antes de tudo: leia .qa/REGRAS.md (regras do motor) e siga. Vale mesmo com o chat aberto em outra pasta.
Etapa 1 de 2: PBI → casos. Não escreva testes.
1. Leia a PBI (`pbis/<pbi>.md`, do `qa baixar`, se existir; descrição, CAs, RGNs, anexos de texto). Comentários antigos e PBIs ligadas só se um CA depender deles.
2. Escreva <pasta_testes>/<pbi>/PBI.md (até 40 linhas): CAs e RGNs numerados, uma linha cada; perfis do escopo (nomes de `qa perfis`); o que só dá para testar no mobile.
3. Casos por leitura conjunta: cruze cada CA com as RGNs que o restringem. Um caso cobre um comportamento observável e cita todos os CAs e RGNs que verifica (ex.: "CA002 + RGN05, RGN07"). RGN sem comportamento na tela vai para "sem cobertura" com o motivo. Estado de erro quando o CA permitir (falha simulada com page.route). Teste só o que a PBI pede.
4. Os casos são os mesmos para todos os perfis do escopo; o que muda por perfil vira valor esperado, nunca caso separado. Liste no fim de casos.md a tabela "Esperado por perfil" (chave | perfil A | perfil B ...).
5. Formato de cada caso (o `qa casos` publica só estas chaves; o resto é anotação):
   `Suíte: <apelido>` antes do primeiro caso (apelidos em ado.test_plans.suites do qa.config.yaml)
   `## CT-01 <título curto>`, `- Título: Validar <comportamento>`, `- Cobre: CA.., RGN..`, `- Prioridade: 1 a 4`, `- Passos:` e abaixo, com dois espaços, `- Dado que`, `- E`, `- Quando`, `- Então` (um comportamento por caso; **negrito** em nome de tela e botão; `{conta:<perfil>}` no lugar do e-mail).
6. Grave em <pasta_testes>/<pbi>/casos-ia.md e cópia em casos.md (casos-ia.md nunca mais muda; ajustes só em casos.md). IDs CT-01, CT-02...
7. No chat, só: tabela CA/RGN → casos, o que ficou sem cobertura e as dúvidas (item por CA/RGN, "Observação:" e "Dúvida:", tom formal e neutro; ou "sem dúvidas").
Depois do meu "aprovado": rode `qa revisao <pbi>`, mostre a linha que ele imprimir e pare. O caso só vai para o Test Plans depois que o teste passar.
