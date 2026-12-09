Antes de tudo: leia .qa/REGRAS.md (regras do motor) e siga. Vale mesmo com o chat aberto em outra pasta.
Etapa 4: anexar as evidências na Task de QA (informo PBI e Task).
1. Rode `qa status <pbi>`. Se a última execução não estiver APROVADO, pare e me avise.
2. Rode `qa evidencias <pbi>` se a pasta de evidências estiver vazia ou for de uma execução antiga.
3. Rode `qa plano <pbi> --task <task>` e me mostre a saída como está. Pare e espere.
4. Só quando eu responder "aprovado <hash>": rode `qa aplicar <pbi> --hash <hash>` e me mostre a saída.
Nunca rode o aplicar com outro hash nem refaça o plano depois do meu "aprovado".
