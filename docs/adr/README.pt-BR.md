# Decisões

[English](README.md) · **Português (Brasil)** · [Español (Latinoamérica)](README.es-419.md)

Um ADR (do inglês *architecture decision record*) é uma nota curta sobre uma decisão: qual era a situação, quais eram as opções, qual foi
escolhida e quanto ela custa. O código mostra *o que* foi feito. Estas páginas guardam o *porquê*, que é a primeira coisa que se esquece.

Aqui estão só as decisões que alguém, com bons motivos, poderia ter tomado de outro jeito. Cada uma conta o seu lado ruim também.

| | Decisão | Em uma frase |
|---|---|---|
| 1 | [Duas APIs, um contrato gravado](0001-two-apis-one-recorded-contract.pt-BR.md) | As respostas exatas de uma API são o teste da outra |
| 2 | [Um SQL para dois bancos, e nenhum ORM](0002-one-sql-for-two-databases.pt-BR.md) | As consultas são escritas uma vez; o que muda fica atrás de uma interface pequena |
| 3 | [Um dono só para o schema](0003-one-owner-for-the-schema.pt-BR.md) | Só o `migrate` mexe nas tabelas, antes de a API subir |
| 4 | [As corridas são decididas no banco](0004-races-are-settled-in-the-database.pt-BR.md) | Travas de linha, em ordem fixa, em transações que podem rodar de novo |
| 5 | [O último admin nunca é bloqueado](0005-the-last-admin-is-never-blocked.pt-BR.md) | Antes deixar alguém tentar adivinhar, devagar, do que deixar fecharem o sistema |
| 6 | [Access tokens curtos, refresh tokens guardados](0006-short-access-tokens-and-stored-refresh-tokens.pt-BR.md) | Uma sessão que pode ser encerrada, e uma cópia que se denuncia |
| 7 | [Um programa nunca tem um login na mão](0007-a-program-never-holds-a-login.pt-BR.md) | Um token pessoal não cria outro, não define senha e não lê convite |
| 8 | [O servidor MCP é um cliente da API](0008-mcp-server-is-a-client.pt-BR.md) | Ele não tem como contornar as regras, e pergunta antes a uma pessoa |
| 9 | [Go com a biblioteca padrão](0009-go-with-the-standard-library.pt-BR.md) | Nenhum framework, e o preço de imitar os detalhes de outra linguagem |
| 10 | [A checagem de vazamento falha aberta](0010-the-breach-check-fails-open.pt-BR.md) | Uma queda lá fora não para os admins daqui |
| 11 | [Trocar de banco exige parar a API](0011-changing-databases-stops-the-api.pt-BR.md) | Um minuto fora do ar, em vez de dois bancos que podem discordar |
| 12 | [Um pod de banco, e políticas testadas](0012-one-database-pod-and-tested-policies.pt-BR.md) | O chart faz pouco pelo banco, e prova o que diz sobre a rede |

As menores, como por que uv ou por que duas checagens de saúde, estão nas [Decisões de design](../../README.pt-BR.md#decisões-de-design) do README.

Uma decisão pode mudar. Nesse caso a página antiga fica, diz qual a substituiu, e a nova recebe o número seguinte.
