Antes de tudo: leia .qa/REGRAS.md (regras do motor) e siga. Vale mesmo com o chat aberto em outra pasta.
Etapa 2: casos de teste da PBI informada.
Leia só <pasta_testes>/<pbi>/PBI.md e o padrão de casos listado na regra qa (Padrões deste projeto).
1. Escreva os casos no padrão, cobrindo cada CA/RGN do PBI.md (cada caso cita o CA/RGN que cobre). Inclua estado de erro quando o CA permitir. Cada caso começa com o ID (CT-01, CT-02...).
1b. Grave exatamente o que você escreveu em <pasta_testes>/<pbi>/casos-ia.md e uma cópia em casos.md. Depois disso, nunca edite casos-ia.md: ele é o registro do que a IA propôs.
2. Rode o lint ou o dry-run do padrão de casos, se houver, e corrija até passar.
3. No chat, mostre só: a tabela CA/RGN -> IDs dos casos, e o que ficou sem cobertura e por quê.
Não publique nada; a publicação só depois do meu "aprovado". Os ajustes que eu pedir vão só em casos.md. Depois do "aprovado", rode `qa revisao <pbi>` e mostre a linha que ele imprimir.
