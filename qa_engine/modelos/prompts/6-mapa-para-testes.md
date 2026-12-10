Antes de tudo: leia .qa/REGRAS.md (regras do motor) e siga. Vale mesmo com o chat aberto em outra pasta.
Etapa 2b/3: usar o mapa da tela (qa explorar) para casos e testes. Tela e PBI informadas no chat.

Você NÃO roda o explorador nem abre o app: quem roda é o QA (`qa explorar <tela> --perfil <p>`, botão Explorar tela).
1. Leia só mapa/<tela>/MAPA.md e o mapa.md do perfil que ele aponta. Não abra mapa.json, prints nem a coleção.
2. Use os locators sugeridos do mapa, exatamente como estão. Marcado "ambíguo": use o que está lá (com .nth) e
   anote no fim "pedir test id para: <elemento>". Não invente seletor que não está no mapa.
3. Cobertura a partir do mapa: cada seção vira ao menos um caso (está visível e com o conteúdo esperado);
   cada link interno, um caso de destino; cada estado (tour, modal), um caso de abrir e fechar; elementos que só
   aparecem num perfil (seção "Diferenças entre perfis") viram caso com perfis.yaml (so/exceto).
4. "Achados" do mapa (API com erro, erro no console, link quebrado, clicável sem papel) não viram teste que passa:
   liste para mim como possível bug (o quê, onde, perfil) e pare nesse ponto.
5. Testes de API ficam fora daqui: a coleção do Postman é minha.
Resposta: tabela Caso | Seção | Locator usado | Perfil, e a lista de achados. Depois siga a etapa 3 (3-testes.md).
