# Referência da API

[English](api-reference.md) · **Português (Brasil)** · [Español (Latinoamérica)](api-reference.es-419.md)

Todas as rotas, com o que cada uma recebe e o que responde. As duas APIs, Python e Go, dão as mesmas respostas. Uma API no ar também mostra isto numa página interativa, em `/docs`.

Nos exemplos, ponha uma senha sua no lugar de `<senha>`: as de sempre, como `Secret@123`, estão em vazamentos conhecidos e recebem um `422`.

| Método | Endpoint | Acesso | Descrição |
|--------|----------|--------|-----------|
| `GET` | `/health` | público | Liveness: o processo está no ar (sem consultar o banco) |
| `GET` | `/health/ready` | público | Readiness: o banco responde a uma consulta em até 2 segundos; senão, `503` |
| `POST` | `/auth/token` | público | Faz login (formulário de senha do OAuth2) e devolve um par de tokens |
| `POST` | `/auth/refresh` | refresh token | Troca um refresh token por um par novo |
| `POST` | `/auth/logout` | refresh token | Revoga um refresh token |
| `POST` | `/auth/accept-invite` | convite | Define uma senha com um convite |
| `GET` | `/users/me` | qualquer usuário | Consulta o próprio perfil |
| `PUT` | `/users/me` | qualquer usuário | Atualiza o próprio nome e e-mail |
| `PUT` | `/users/me/password` | qualquer usuário, com login | Troca a própria senha |
| `GET` | `/users/me/tokens` | qualquer usuário, com login | Lista os próprios tokens pessoais |
| `POST` | `/users/me/tokens` | qualquer usuário, com login | Cria um token pessoal, mostrado só desta vez |
| `DELETE` | `/users/me/tokens/{token_id}` | qualquer usuário, com login | Revoga um token pessoal |
| `GET` | `/users` | admin | Lista usuários (paginação e filtros) |
| `GET` | `/users/{user_id}` | admin | Busca um usuário pelo ID |
| `POST` | `/users` | admin | Cria um usuário (com papel, com ou sem senha) |
| `POST` | `/users/{user_id}/invite` | admin, com login | Cria um convite para um usuário sem senha, mostrado só desta vez |
| `PUT` | `/users/{user_id}` | admin | Atualiza um usuário, inclusive papel e senha |
| `PATCH` | `/users/{user_id}/inactivate` | admin | Inativa um usuário |
| `PATCH` | `/users/{user_id}/reactivate` | admin | Reativa um usuário |
| `PATCH` | `/users/{user_id}/unblock` | admin | Desbloqueia um usuário |
| `DELETE` | `/users/{user_id}` | admin | Exclui um usuário |

Não existe cadastro público: só um admin cria usuários. "Com login" quer dizer que a rota recusa um
[token pessoal](#tokens-pessoais).

## Autenticação

O login usa o fluxo de senha do OAuth2: um formulário com o e-mail no campo `username`.

```bash
curl -X POST http://localhost:8000/auth/token \
  -d "username=admin@example.com" -d "password=<senha>"
```

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "refresh_token": "kq3L...",
  "token_type": "bearer",
  "expires_in": 900
}
```

Mande o access token em toda rota protegida:

```bash
curl http://localhost:8000/users/me -H "Authorization: Bearer $ACCESS_TOKEN"
```

Quando ele expirar (`ACCESS_TOKEN_EXPIRE_MINUTES`), troque o refresh token por um par novo. Cada
refresh token vale uma vez só: o par que volta substitui o anterior.

```bash
curl -X POST http://localhost:8000/auth/refresh \
  -H "Content-Type: application/json" -d "{\"refresh_token\": \"$REFRESH_TOKEN\"}"
```

O logout encerra o refresh token (`POST /auth/logout` com o mesmo corpo, responde `204`). O access
token continua válido até expirar, por isso a vida dele é curta.

- Os refresh tokens são strings aleatórias guardadas só como hash SHA-256 e expiram depois de
  `REFRESH_TOKEN_EXPIRE_DAYS`.
- Mandar de novo um refresh token que já foi trocado, num refresh ou num logout, apaga todos os
  refresh tokens daquele usuário: é sinal de que o token vazou. Por isso, faça logout com o mais novo.
- Trocar a senha, inativar ou excluir um usuário revoga os refresh tokens dele.
- Um refresh token que terminou sem ser trocado (um logout, uma senha nova, uma inativação, um
  refresh de usuário bloqueado ou inativo) só é recusado se aparecer de novo: as sessões
  abertas depois disso continuam.
- O login apaga do banco os refresh tokens expirados do usuário.
- Toda requisição lê o usuário de novo, então um usuário bloqueado, inativo ou excluído perde o
  acesso na hora, mesmo com um access token válido.
- Uma senha errada recebe o mesmo `401`, seja o e-mail desconhecido, seja o usuário bloqueado ou
  inativo; o `403` de usuário bloqueado ou inativo só vem com a senha certa. Assim, a API não
  revela quais contas existem nem o estado delas.
- Uma senha atual errada em `PUT /users/me/password` conta como uma senha errada no login, para o
  mesmo `MAX_LOGIN_ATTEMPTS`. A que bloqueia ainda recebe `400`, e toda requisição seguinte, mesmo
  com o mesmo token, recebe `403`. Uma troca que dá certo zera a contagem. O bloqueio não acaba com
  os refresh tokens, mas um usuário bloqueado não consegue fazer refresh.

## Tokens pessoais

Um programa, como o [servidor MCP](mcp-server.pt-BR.md), não deveria guardar a sua senha. Faça login e crie
um token pessoal para ele:

```bash
curl -X POST http://localhost:8000/users/me/tokens \
  -H "Authorization: Bearer $ACCESS_TOKEN" -H "Content-Type: application/json" \
  -d '{"name": "servidor MCP", "scope": "read", "expires_in_days": 90}'
```

A resposta traz o token, que começa com `dum_pat_`. Ele só aparece desta vez: o banco guarda apenas o
hash SHA-256. Mande-o como um access token, em `Authorization: Bearer`.

- O `scope` é `read` (o padrão), que só permite `GET`, ou `read:write`. O que o escopo não permite
  recebe `403`.
- Ele expira depois de `expires_in_days`, de 1 a 365 (padrão 90), e não pode ser renovado. Cada usuário
  tem no máximo 20 que ainda funcionam; um a mais recebe `409`.
- Ele age como o dono, relido do banco em toda requisição. Com o dono bloqueado ou inativo, a
  resposta é `403`, e o token volta a funcionar quando ele é reativado. Trocar a senha não o revoga.
- Ele nunca gerencia tokens, define uma senha nem lê um convite, seja qual for o escopo. Senão, quem
  roubasse um conseguiria um login e continuaria com acesso depois da revogação. Por isso, o token
  `read:write` de um admin só cria usuários [sem senha](#usuários-sem-senha).
- `GET /users/me` mostra o escopo do token usado na chamada, em `token_scope` (`null` depois de um
  login), para um programa saber o que pode fazer.
- `GET /users/me/tokens` lista os seus, com o último uso (com até 5 minutos de atraso). Os expirados
  ficam na lista até você criar outro. `DELETE /users/me/tokens/{token_id}` revoga um na hora.
- Ninguém mais vê ou revoga os seus tokens, nem um admin. Para cortar todos de uma vez, um admin inativa
  o usuário.

## Criar usuário

```http
POST /users
Authorization: Bearer <access token de um admin>
Content-Type: application/json

{
  "name": "Alice Silva",
  "email": "alice@example.com",
  "password": "<senha>",
  "role": "user"
}
```

O `role` é `admin` ou `user` (padrão `user`).

**Resposta** `201 Created`

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "name": "Alice Silva",
  "email": "alice@example.com",
  "role": "user",
  "is_active": true,
  "is_blocked": false,
  "is_pending": false,
  "created_at": "2026-03-20T21:00:00Z",
  "updated_at": "2026-03-20T21:00:00Z"
}
```

## Usuários sem senha

Deixe o `password` de fora (ou mande `null`) e o usuário é criado com `is_pending: true`: ninguém sabe
uma senha para ele, então ele não consegue entrar. Ele define a senha com um convite, que um admin pede:

```bash
curl -X POST http://localhost:8000/users/$USER_ID/invite -H "Authorization: Bearer $ACCESS_TOKEN"
```

```json
{
  "invite": "dum_inv_...",
  "expires_at": "2026-03-21T21:00:00Z"
}
```

Entregue o convite à pessoa, que escolhe a senha e depois faz login normalmente:

```bash
curl -X POST http://localhost:8000/auth/accept-invite \
  -H "Content-Type: application/json" -d '{"invite": "dum_inv_...", "password": "<senha>"}'
```

- Um convite funciona uma vez, por 24 horas. Ele só aparece desta vez: o banco guarda apenas o hash
  SHA-256. Pedir outro substitui o anterior.
- Ele vale tanto quanto uma senha, então um token pessoal não consegue pedir um: o admin faz login. A
  API não manda e-mail. Repasse o convite por um canal de confiança.
- Um convite desconhecido, expirado, usado, substituído ou cancelado recebe sempre o mesmo `400`. Uma
  senha recusada não gasta o convite.
- Quando um admin define a senha (`PUT /users/{user_id}`), o usuário deixa de estar pendente e o convite
  é cancelado. Inativar o usuário também cancela o convite: depois de reativar, peça outro.
- Senhas erradas não bloqueiam um usuário pendente: não há o que adivinhar, e quem soubesse o e-mail
  poderia bloqueá-lo antes mesmo de ele começar.
- Um admin pendente não conta como admin que consegue entrar, então o último que consegue continua
  protegido.

## Listar usuários

```http
GET /users?limit=20&offset=0&name=alice&is_active=true
```

```json
{
  "total": 1,
  "limit": 20,
  "offset": 0,
  "users": [...]
}
```

## Parâmetros de consulta

| Parâmetro | Tipo | Padrão | Descrição |
|-----------|------|--------|-----------|
| `limit` | int | 20 | Quantidade de registros retornados (máximo: 100) |
| `offset` | int | 0 | Quantidade de registros pulados |
| `name` | string | — | Filtra pelo nome (busca parcial) |
| `email` | string | — | Filtra pelo e-mail (busca parcial) |
| `is_active` | bool | — | Filtra pelo status de ativo |

## Regras de validação

| Campo | Regras |
|-------|--------|
| `name` | Só letras e espaços (acentos são aceitos), com pelo menos 2 palavras |
| `email` | Formato válido, convertido para minúsculas e único |
| `password` | De 8 a 32 caracteres e no máximo 72 bytes (uma letra acentuada ocupa 2 bytes, um emoji 4), com pelo menos uma letra maiúscula, uma minúscula, um dígito e um caractere especial; guardada como hash bcrypt |
| `role` | `admin` ou `user` |

**Senhas vazadas.** Sempre que uma senha é definida (`POST /users`, `PUT /users/{user_id}` com
senha, `PUT /users/me/password`, um convite aceito e o primeiro admin), a API a consulta no
[Pwned Passwords do Have I Been Pwned](https://haveibeenpwned.com/Passwords) e a recusa com `422`
quando ela aparece em algum vazamento conhecido. Só os 5 primeiros caracteres hexadecimais do SHA-1
da senha são enviados (k-anonimato, com padding); a comparação acontece na própria API. O login
nunca faz a checagem, então quem teve a senha vazada depois continua conseguindo entrar e trocá-la.
Se a checagem não tiver resposta (erro de rede, timeout, status diferente de 200), a senha é aceita
e um aviso vai para o log. O `BREACHED_PASSWORD_CHECK` desliga a checagem (`off`) ou só registra o
aviso (`warn`). O `uv run seed` grava direto no banco, então nunca passa pela checagem.

## Respostas de erro

| Status | Situação |
|--------|----------|
| `400 Bad Request` | Senha atual errada na troca de senha; o convite não funciona; um corpo que não dá para ler, como um com caracteres quebrados |
| `401 Unauthorized` | E-mail ou senha inválidos; token ausente, inválido, expirado ou revogado |
| `403 Forbidden` | Usuário bloqueado ou inativo (no login, só com a senha certa); rota só para admins; o token pessoal não permite |
| `404 Not Found` | O usuário não existe; você não tem nenhum token pessoal com esse ID |
| `409 Conflict` | E-mail já cadastrado; a ação deixaria o sistema sem nenhum admin que consiga entrar; você já tem 20 tokens pessoais; um convite para quem já tem senha, está bloqueado ou está inativo |
| `413 Content Too Large` | O corpo da requisição passa de 16 KiB |
| `422 Unprocessable Entity` | Requisição inválida; a senha nova aparece em um vazamento |
| `503 Service Unavailable` | Só em `/health/ready`: o banco não responde |

O `detail` é uma mensagem, exceto no `422` de uma requisição inválida, em que é uma lista. Cada erro
dela tem só `type`, `loc` e `msg` e nunca repete o que foi enviado, então uma senha recusada não
volta na resposta:

```json
{
  "detail": [
    {
      "type": "string_too_short",
      "loc": ["body", "password"],
      "msg": "String should have at least 8 characters"
    }
  ]
}
```
