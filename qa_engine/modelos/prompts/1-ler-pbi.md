Antes de tudo: leia .qa/REGRAS.md (regras do motor) e siga. Vale mesmo com o chat aberto em outra pasta.
Etapa 1: ler a PBI informada.
1. Leia a PBI (descrição, CAs, RGNs, anexos de texto). Não leia comentários antigos nem PBIs ligadas, salvo se um CA depender delas.
2. Rode `qa novo <pbi>` e escreva <pasta_testes>/<pbi>/PBI.md com, no máximo, 40 linhas:
   - CAs e RGNs numerados, uma linha cada, no texto original resumido;
   - perfis afetados (nomes do qa.config.yaml; confira em qa perfis) e plataformas (Web, Android, iOS);
   - se a funcionalidade junta várias PBIs, a lista delas (a pasta fica com a PBI principal);
   - o que não dá para testar na web (vai para o mobile manual).
3. No chat, me mostre só as dúvidas no formato: item numerado por RGN/CA, "Observação:" e "Dúvida:", tom formal e neutro. Sem dúvida, diga "sem dúvidas".
Não escreva casos nem testes nesta etapa.
