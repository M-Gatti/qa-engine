Adaptação única do qa-engine a este projeto. Faça UMA parte por chat (A, B ou C), na ordem.

A. Configuração e login
1. Preencha qa.config.yaml: base_url_env, perfis (nomes e variáveis QA_* que já existem no .env; não leia os valores), ado.organizacao/projeto e navegador.canal se não houver chromium.
2. Porte o login automático que já existe neste harness para login/login.setup.ts: mesmos passos, credenciais por credenciais(perfil), termine com salvarSessao(page, perfil) (ela já guarda o sessionStorage). Troca de perfil dentro da mesma conta, se fizer parte do login, também entra aqui (perfis com a mesma "sessao" no qa.config.yaml).
3. Rode `qa setup --checar` e `qa login --forcar`. Pare quando os perfis disserem "login feito".

B. Prova com uma PBI já fechada
1. Copie os testes web da PBI já automatizada para testes/<pbi>/<pbi>.spec.ts, trocando os imports para ../../.qa/motor/fixtures e ../../.qa/motor/interacao (mantenha os helpers do projeto se forem melhores; não duplique).
2. Rode `qa rodar <pbi>`. Critério: mesmo resultado da execução antiga e 1 vídeo por perfil + PDF em saida/<pbi>/evidencias/.

C. Padrões
1. Preencha a seção "Padrões deste projeto" da regra .cursor/rules/qa.mdc com os arquivos reais do padrão de casos e do script de publicação.
2. Desligue as regras antigas que repetem o que a regra qa já diz (me liste antes de desligar).
