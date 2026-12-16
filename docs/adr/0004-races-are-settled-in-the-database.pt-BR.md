# 4. As corridas são decididas no banco

[English](0004-races-are-settled-in-the-database.md) · **Português (Brasil)** · [Español (Latinoamérica)](0004-races-are-settled-in-the-database.es-419.md)

**Aceita**, na 3.0.0 para algumas corridas, para todas na 4.0.0 · [Todas as decisões](README.pt-BR.md)

## A situação

Uma corrida acontece quando o resultado depende de qual de duas requisições chega primeiro. Dois admins removem um ao outro no mesmo segundo, cada um vê que o outro continua lá, e
o sistema fica sem ninguém. Com várias cópias da API, uma trava na memória de uma delas não ajuda.

Até a 2.x isso não aparecia: o banco era o DuckDB, um arquivo único que aceita um escritor por vez, então só uma cópia da API podia rodar.

## As opções

- **O nível de isolamento mais rígido** (`SERIALIZABLE`). O banco recusa o que não poderia ter acontecido uma coisa de cada vez. As regras ficam mais simples, qualquer transação pode falhar, e os
  dois bancos fazem isso de jeitos muito diferentes.
- **Um número de versão em cada linha**, conferido na hora de escrever. Bom quando o conflito é numa linha só. "Precisa sobrar um admin" é sobre várias.
- **Um serviço de travas fora**, como o Redis. Mais uma coisa para rodar, e mais uma que para.
- **Travas nas linhas**, no banco que já está ali.

## A decisão

Travas de linha, com três regras: sempre na mesma ordem (primeiro os admins que conseguem entrar, depois o usuário), nunca com trabalho lento dentro, e sempre numa função que possa rodar de novo se um
deadlock fizer o banco encerrá-la. Para um e-mail por usuário, um índice único.

Cada trava tem um teste que falha sem ela, nos dois bancos. Quando as duas APIs rodam ao mesmo tempo, cada uma espera pelas travas da outra, e isso também tem teste.

## O que custa e o que dá

- **Vale para qualquer número de cópias**, e para as duas APIs juntas.
- **O código lê um usuário duas vezes**: antes do trabalho lento, e de novo sob a trava.
- **A ordem é uma convenção.** Nada na linguagem impede alguém de travar ao contrário. O deadlock que vem daí é repetido, não evitado.
- **É difícil escrever bem um teste de corrida.** No MySQL, alguns passavam sem a nossa trava, porque o banco tinha as dele. É preciso tirar a trava e ver o teste falhar.
