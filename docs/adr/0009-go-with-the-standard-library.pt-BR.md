# 9. Go com a biblioteca padrão

[English](0009-go-with-the-standard-library.md) · **Português (Brasil)** · [Español (Latinoamérica)](0009-go-with-the-standard-library.es-419.md)

**Aceita**, para a 4.0.0 · [Todas as decisões](README.pt-BR.md)

## A situação

A segunda API precisava ser natural para quem escreve Go, e igual à primeira até nas mensagens. Os dois desejos puxam para lados diferentes.

## As opções

- **Um framework** (Gin, Echo, Fiber) com uma biblioteca de validação. Rápido para começar. Mas as mensagens e a ordem dos erros são as deles, e o contrato pede as do Pydantic.
- **A biblioteca padrão**, com um pacote só para o que ela não tem.

## A decisão

`net/http` para as rotas, `database/sql` para os dois bancos, `log/slog` para o log. De fora vêm os dois drivers de banco, o JWT e os pacotes da própria equipe do Go para bcrypt e para nomes de domínio internacionais.

Escrevemos o que o contrato exige e nenhuma biblioteca dá: um leitor de JSON que conta a posição de um erro como o Python, a validação com os mesmos textos e as regras de e-mail. Cada um foi comparado com a versão em Python em entradas aleatórias.

## O que custa e o que dá

- **Uma imagem de 18 MB**, com o programa, os certificados e mais nada. Em repouso ela usa uns poucos megabytes de memória, onde a de Python usa por volta de cem.
- **Poucas dependências** para atualizar e em que confiar.
- **Um leitor de JSON próprio é algo que ninguém deveria querer.** Só existe porque o contrato inclui a posição de uma vírgula. Sem essa exigência, o `encoding/json` é a resposta certa.
- **O que viria pronto num framework fica por nossa conta**: o redirecionamento da barra no fim, o 405, os limites de tamanho e de tempo.
- **A tabela de rotas é segura por padrão.** Uma linha que não diz nada exige login e recusa tokens pessoais, o que foi fácil numa tabela nossa.
