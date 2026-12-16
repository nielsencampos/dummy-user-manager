# 2. Um SQL para dois bancos, e nenhum ORM

[English](0002-one-sql-for-two-databases.md) · **Português (Brasil)** · [Español (Latinoamérica)](0002-one-sql-for-two-databases.es-419.md)

**Aceita**, sem ORM desde a 1.0, para dois bancos na 4.0.0 · [Todas as decisões](README.pt-BR.md)

## A situação

A API tem quatro tabelas e consultas simples, e precisa se comportar igual no PostgreSQL e no MySQL. Um ORM (uma biblioteca que transforma objetos em linhas e escreve o
SQL por você) é a resposta de costume para as duas coisas.

## As opções

- **Um ORM**, como o do SQLAlchemy. Menos SQL para escrever, e ele conhece os dois dialetos. Mas a parte difícil aqui são as travas e o que cada banco faz enquanto espera, que um
  ORM não resolve, e ainda esconde.
- **Um conjunto de consultas para cada banco.** Cada um no seu melhor, e toda correção feita duas vezes.
- **Um conjunto só, escrito no que os dois entendem**, com o resto atrás de uma interface.

## A decisão

A terceira. Os repositories têm SQL puro, com parâmetros. O que não dá para compartilhar fica nas *engines*: a conexão, a cláusula que trava uma linha, a busca que ignora maiúsculas e o
significado de cada número de erro. As duas APIs fazem isso do mesmo jeito.

Para caber nos dois, o SQL abre mão de alguns confortos. Não há `RETURNING`, por exemplo: a aplicação cria o ID e lê a linha de volta na mesma transação.

## O que custa e o que dá

- **Dá para ler o que roda.** A consulta lenta é a que está no arquivo, não uma que uma biblioteca montou.
- **Uma regra nova é escrita uma vez**, e os testes a rodam nos dois bancos.
- **Nada impede alguém de escrever um SQL que só um deles entende**, a não ser os testes.
- **O melhor de cada banco fica sem uso.** É o preço de poder trocar.
- **O SQLAlchemy é instalado mesmo assim**, porque as migrations precisam dele, e ele empresta o pool de conexões ao MySQL. Nenhuma consulta passa por ele.
- Com um banco só, tudo isto seria mais simples. É o que recomendamos para a maioria dos projetos.
