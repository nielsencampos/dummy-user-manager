# 6. Access tokens curtos, refresh tokens guardados

[English](0006-short-access-tokens-and-stored-refresh-tokens.md) · **Português (Brasil)** · [Español (Latinoamérica)](0006-short-access-tokens-and-stored-refresh-tokens.es-419.md)

**Aceita**, desde a 2.0.0 · [Todas as decisões](README.pt-BR.md)

## A situação

Depois do login, cada requisição precisa provar quem a mandou. O que serve de prova pode ser copiado, então a pergunta é por quanto tempo uma cópia funciona, e se alguém percebe.

## As opções

- **Uma sessão guardada no banco, e um cookie.** Simples, e fácil de encerrar. É a melhor escolha para a maioria dos sites. Aqui os clientes também são programas, e um cookie pede cuidados próprios com requisições forjadas por outros sites.
- **Um token longo que se prova sozinho** (um JWT, que traz uma assinatura). Nenhuma consulta para conferir, e nenhum jeito de encerrar antes da hora.
- **Dois tokens:** um curto que se prova sozinho, e um longo que fica guardado e funciona uma vez.

## A decisão

Dois. O access token é um JWT e dura 15 minutos. O refresh token é um texto aleatório que dura 7 dias, do qual guardamos só um hash. Usá-lo dá um par novo e gasta o antigo. Se um já gasto aparece, todas as
sessões daquele usuário acabam: alguém tem uma cópia, e não dá para saber quem.

A API ainda lê o usuário em toda requisição, então o JWT poupa a busca de uma sessão, não a ida ao banco. Preferimos que um bloqueio valha na hora.

## O que custa e o que dá

- **Um refresh token roubado se denuncia** na segunda vez em que é usado.
- **Só uma troca deixa um token gasto para trás.** Um logout, uma senha nova, uma inativação e um refresh de usuário bloqueado ou inativo apagam os seus, e o fim de todas as sessões depois de uma cópia também. Um aparelho antigo que volta é recusado, e as sessões abertas desde então continuam.
- **Um logout encerra o refresh token**, e o access token continua por até 15 minutos. Uma lista de tokens recusados resolveria, e seria a sessão guardada que evitamos.
- **Um logout com um token gasto também é uma cópia**, e encerra todas as sessões. Senão, quem trocou a cópia primeiro ficaria com o token novo, e o cliente que fez logout nunca mais mandaria o antigo. Um cliente que faz logout com o token que acabou de trocar paga o mesmo preço.
- **Um cliente que perde a resposta de um refresh precisa fazer login de novo.** Tentar com o mesmo token parece um roubo.
- **Uma chave de assinatura para todas as cópias da API.** Quem a tem pode ser qualquer um. Trocá-la acaba com os access tokens, mas as sessões sobrevivem, pelos refresh tokens.
