# Casos: PBI 300

Suíte: loja

## CT-01 Menu da conta mostra o e-mail de quem entrou
- Cobre: CA001
- Passos:
  - Dado que a pessoa entrou na loja
  - Quando abrir o menu da conta
  - Então deve ver o próprio e-mail

## CT-02 Produto adicionado aparece na cesta com quantidade 1
- Cobre: CA002
- Massa: cesta vazia
- Passos:
  - Dado que o cliente está com a cesta vazia
  - Quando adicionar um produto pela lista
  - Então a cesta deve mostrar o produto com quantidade 1

## CT-03 Busca mostra o produto procurado
- Cobre: CA003
- Passos:
  - Quando buscar por "apple"
  - Então deve ver o produto na lista

## CT-04 Administrador vê as contas cadastradas
- Cobre: CA004
- Passos:
  - Dado que o administrador entrou na loja
  - Quando abrir a administração
  - Então deve ver a lista de contas

## CT-05 Cliente não entra na administração
- Cobre: CA004
- Passos:
  - Dado que o cliente entrou na loja
  - Quando abrir o endereço da administração
  - Então deve ver o aviso de acesso negado
