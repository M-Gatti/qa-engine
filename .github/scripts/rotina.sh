#!/usr/bin/env bash
# Rotina diária do qa-engine (spec 0020), usada pela rotina e pela checagem de PR.
# Uso: rotina.sh <pasta_trabalho> <pasta_dados|-> <destino_site>
#   <pasta_dados>  clone da branch `dados` (histórico); "-" para rodar sem histórico (PR)
# Sai com 0 mesmo se um teste falhar: quem decide o vermelho é o workflow, pelo arquivo <pasta_trabalho>/falhou.
set -uo pipefail

TRAB=$1; DADOS=$2; SITE=$3
RAIZ=$(cd "$(dirname "$0")/../.." && pwd)
JUICE_IMAGEM=${JUICE_IMAGEM:-bkimminich/juice-shop:v20.5.0}
PARES=(todomvc-publico:TODO-1 juice-shop:LOJA-1)

mkdir -p "$TRAB"
cp -r "$RAIZ/demo/todomvc" "$TRAB/todomvc-publico"
cp -r "$RAIZ/demo/juice-shop" "$TRAB/juice-shop"
mkdir -p "$TRAB/juice-shop/saida"

# Juice Shop (OWASP, MIT) numa cópia local: não pesa em site de ninguém e não cai se o site público cair
for imagem in "$JUICE_IMAGEM" bkimminich/juice-shop:latest; do   # versão fixa; se a tag sumir, a mais recente
  docker run -d --name juice -p 3000:3000 "$imagem" >/dev/null 2>&1 || continue
  for _ in $(seq 1 60); do
    curl -fsS http://127.0.0.1:3000/rest/admin/application-version >/dev/null 2>&1 && break
    sleep 2
  done
  echo "Juice Shop: $imagem"; break
done
if ! curl -fsS http://127.0.0.1:3000/rest/admin/application-version >/dev/null 2>&1; then
  echo "A cópia do Juice Shop não subiu nesta execução ($JUICE_IMAGEM)." > "$TRAB/juice-shop/saida/indisponivel.txt"
  echo "::warning::Juice Shop indisponível: a suíte fica cinza e não conta como falha"
fi

ARGS=()
for par in "${PARES[@]}"; do ARGS+=("$TRAB/${par%%:*}:${par#*:}"); done
if [ "$DADOS" != "-" ]; then
  python "$RAIZ/.github/scripts/historico.py" trazer "$DADOS" "${ARGS[@]}"
fi

rm -f "$TRAB/falhou"
for par in "${PARES[@]}"; do
  proj=${par%%:*}; pbi=${par#*:}
  if [ -f "$TRAB/$proj/saida/indisponivel.txt" ]; then
    echo "### $proj: indisponível" >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
    continue
  fi
  ( cd "$TRAB/$proj" || exit 1
    qa setup >/dev/null || { echo "setup falhou em $proj"; touch "$TRAB/falhou"; }
    qa rodar "$pbi" --mesmo-reprovado || touch "$TRAB/falhou"
    qa resumo --dias 1 || true
    { echo "### $proj"; echo; cat saida/resumo.md 2>/dev/null; echo; } >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
  )
done

python "$RAIZ/.github/scripts/montar_pages.py" "$SITE" "$TRAB/todomvc-publico" "$TRAB/juice-shop"
docker rm -f juice >/dev/null 2>&1 || true
exit 0
