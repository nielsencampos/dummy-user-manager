# 7. Um programa nunca tem um login na mão

[English](0007-a-program-never-holds-a-login.md) · **Português (Brasil)** · [Español (Latinoamérica)](0007-a-program-never-holds-a-login.es-419.md)

**Aceita**, para a 4.0.0 · [Todas as decisões](README.pt-BR.md)

## A situação

Um programa que usa a API, como o servidor MCP, precisa de uma credencial que funcione sem ninguém por perto. Até a 3.x ele tinha o e-mail e a senha de um admin num arquivo de configuração. Quem lesse o arquivo virava
o admin, e podia trocar a senha dele.

Há uma segunda metade. Um programa pode criar um usuário, e esse usuário precisa de uma primeira senha. Se o programa a vê, consegue entrar como ele. Com um modelo de IA, ela ainda ficaria numa conversa.

## As opções

Para a credencial: continuar com a senha, ter um tipo de conta separado para programas, ou deixar cada pessoa criar **tokens pessoais**, como no GitHub.

Para a primeira senha: o programa inventa uma, a API manda um **e-mail** com um link, a API devolve um **convite** ao programa, ou um admin busca o convite **fora** do programa.

## A decisão

Tokens pessoais, que uma pessoa cria depois de fazer login. Cada um tem nome, validade e escopo: só ler, ou ler e escrever. Ele pode o que o dono pode, menos tudo que encosta numa credencial: não
cria tokens, não define senha e não lê convite.

Um usuário criado sem senha fica *pendente*. A resposta diz só isso. Um admin que fez login pede o convite, que aparece uma vez, funciona uma vez e dura 24 horas.

## O que custa e o que dá

- **Um token vazado acaba quando você o revoga.** Ele não consegue deixar outra porta aberta atrás de si.
- **Cada requisição procura o token no banco**, para que uma revogação valha na hora. O último uso é gravado no máximo a cada 5 minutos, para que ler não vire escrever.
- **Uma rota nova é fechada para esses tokens** até alguém abri-la por escrito.
- **Há um passo à mão:** o admin precisa fazer login, pegar o convite e entregá-lo, de um jeito seguro que fica por conta dele.
- **Sem e-mail, também não há "esqueci minha senha".** Um admin precisa definir outra. O e-mail traria um servidor, mais um segredo e mais uma saída da rede.
- **Um token que escreve ainda é poderoso.** Ele consegue inativar pessoas. Dê a ele uma vida curta.
