# Decisões

[English](README.md) · **Português (Brasil)** · [Español (Latinoamérica)](README.es-419.md)

Um ADR (do inglês *architecture decision record*) é uma nota curta sobre uma decisão: qual era a situação, quais eram as opções, qual foi
escolhida e quanto ela custa. O código mostra *o que* foi feito. Estas páginas guardam o *porquê*, a primeira coisa que se esquece.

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
| 13 | [Ninguém passa por cima da branch main](0013-nobody-bypasses-the-main-branch.pt-BR.md) | O dono também espera o CI |
| 14 | [Um site que lê os textos onde eles estão](0014-a-site-that-reads-the-texts-where-they-are.pt-BR.md) | Um texto só, no GitHub e no site, sem cópia |

As menores, como por que uv ou por que duas checagens de saúde, estão [no final](#as-perguntas-pequenas).

Uma decisão pode mudar. Nesse caso a página antiga fica, diz qual a substituiu, e a nova recebe o número seguinte.

## As perguntas pequenas

Estas não precisam de uma página só para elas, e valem para as duas APIs e os dois bancos.

**Por que um pool de conexões, em autocommit?**
Abrir uma conexão custa uma ida e volta na rede e trabalho no servidor do banco, então cada cópia da API mantém um pool, com no máximo 10 conexões, e os repositórios pegam uma emprestada para cada comando ou transação. Em autocommit, um comando fora de uma transação é salvo na hora: um login que falhou continua contado depois que a requisição termina com 401. O que precisa ser tudo ou nada abre uma transação, à vista de todos.

**Por que `unblock` faz o mesmo que `reactivate`?**
Os dois deixam o usuário ativo, desbloqueado e com a contagem de logins errados em zero. A diferença é para quem servem: `reactivate` é para quem um admin inativou, e `unblock`, para quem errou a senha vezes demais. Como o resultado é o mesmo, `unblock` chama `reactivate`.

**Por que não existe uma rota para bloquear um usuário?**
Bloquear não é algo que um admin faz. Acontece sozinho, depois de `MAX_LOGIN_ATTEMPTS` senhas erradas seguidas. Para tirar o acesso de alguém, um admin inativa a pessoa.

**Por que não existe cadastro público?**
Quem opera esta API são os admins, então só eles criam usuários. O primeiro admin vem do `uv run create-admin` ou das variáveis `ADMIN_*`, nunca de uma senha no código.

**Por que duas checagens de saúde?**
O `/health` só diz que o processo está no ar, e o Kubernetes reinicia o pod que falha nele: reiniciar não conserta um banco fora do ar. O `/health/ready` consulta o banco, e o pod que falha nele só deixa de receber tráfego até voltar a passar.

**Por que uv?**
Ele instala as dependências a partir de um lockfile, então todo mundo fica com as mesmas versões, cria o ambiente virtual e roda os comandos: uma ferramenta rápida em vez de três ou quatro.

**Por que loguru, e o que o Go usa?**
Em Python, o loguru escreve na tela e num arquivo com rotação, com uma chamada para cada um, onde o `logging` padrão pede mais. O Go já tem o `log/slog` na biblioteca padrão, e escreve só na tela, onde os contêineres esperam um log.

**Por que o PyMySQL, e não o driver da Oracle?**
O PyMySQL é o mais usado, tem a licença MIT, como a nossa, e aceita uma conexão aberta por nós. É assim que a API percebe em uns 10 segundos que um servidor sumiu, sem pôr limite numa consulta lenta. O driver da Oracle e o `mysqlclient` são GPL.

**Por que a imagem em Python tem 480 MB?**
Ela tem o Python, o uv e os pacotes duas vezes, porque passar os arquivos para outro usuário guarda uma segunda cópia. Dava para ser menor. Ficou assim porque a receita é simples de ler e a imagem também roda as migrations e os outros comandos para as duas APIs. Quem quer uma imagem pequena já tem uma, em Go, com 18 MB.
