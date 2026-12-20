# Modelo de dados

[English](data-model.md) · **Português (Brasil)** · [Español (Latinoamérica)](data-model.es-419.md)

Para que serve cada tabela e cada coluna do banco, com os tipos e as regras. Um teste compara esta página com o banco de verdade, então ela não envelhece em silêncio.

São quatro tabelas: os usuários, os dois tipos de token e os convites. Quem cria são as migrations em
`src/dummy_user_manager/db/migrations/`; a API nunca cria nem altera uma tabela. O PostgreSQL e o MySQL têm as
mesmas tabelas e colunas, cada um com os seus tipos.

As tabelas e as colunas também têm comentários no próprio banco, em inglês, que dizem o mesmo que o começo de cada
descrição abaixo. Assim, um cliente de banco ou um catálogo de dados já mostra a explicação: `\d+ users` no psql,
`SHOW FULL COLUMNS FROM users` no MySQL. O comentário de uma tabela começa com `dummy-user-manager:`, e é por aí que
as migrations do MySQL reconhecem as tabelas delas.

- **Pode ser vazio** diz se a coluna aceita `NULL` e o que o `NULL` significa ali.
- **Padrão** é o que o banco grava quando nada é enviado, do jeito que o PostgreSQL escreve. Para a hora atual, o MySQL
  usa `CURRENT_TIMESTAMP(6)`.
- **Os IDs** são UUIDs aleatórios, gerados pela API. O MySQL guarda em 16 bytes: use `BIN_TO_UUID(id)` para conseguir ler.
- **Os horários** estão em UTC. O PostgreSQL sabe disso e mostra no fuso horário da sua sessão. Os do MySQL não têm
  fuso: leia como UTC.

## `users`

Uma linha por usuário da API, possa ele fazer login agora ou não. Quem cria é um admin, e também o `create-admin`, as
variáveis `ADMIN_*` e o `seed`. Só um admin exclui, de vez, e os tokens e o convite do usuário vão junto. Inativar
mantém a linha.

| Coluna | PostgreSQL | MySQL | Pode ser vazio | Padrão | O que é |
|---|---|---|---|---|---|
| `id` | `UUID` | `BINARY(16)` | Não | `gen_random_uuid()`, só no PostgreSQL | UUID aleatório do usuário, para o qual as outras tabelas apontam. Chave primária; nunca muda. |
| `name` | `TEXT` | `VARCHAR(255)` | Não | - | Nome completo: pelo menos nome e sobrenome. Letras e espaços, com acentos. Pode repetir. |
| `email` | `TEXT` | `VARCHAR(320)` | Não | - | O que o usuário digita para fazer login, em minúsculas; dois usuários nunca têm o mesmo. O índice em `lower(email)` garante isso, mesmo que outra coisa grave na tabela. |
| `password` | `TEXT` | `VARCHAR(255)` | Não | - | Hash bcrypt, nunca a senha em si. Um usuário pendente também tem um, de um segredo aleatório descartado na hora. |
| `role` | `TEXT` | `VARCHAR(16)` | Não | `'user'` | Um `admin` administra todos os usuários; um `user`, só a própria conta. O banco recusa qualquer outro valor. |
| `is_active` | `BOOLEAN` | `TINYINT(1)` | Não | `true` | Falso quando um admin desativou a conta. Até um admin reativar, o usuário não consegue fazer login nem usar um token. Os refresh tokens dele são cancelados de vez. |
| `is_blocked` | `BOOLEAN` | `TINYINT(1)` | Não | `false` | Verdadeiro depois de senhas erradas demais em sequência, até um admin desbloquear. Enquanto isso, o usuário não consegue fazer login nem usar um token. Nunca acontece com o último admin que consegue fazer login. |
| `failed_login_attempts` | `INTEGER` | `INT` | Não | `0` | Senhas erradas em sequência; volta a 0 em um login ou quando um admin desbloqueia o usuário. Reativar também zera, e trocar a própria senha também, operação em que uma senha atual errada também conta. Ao chegar em `MAX_LOGIN_ATTEMPTS`, o usuário é bloqueado. Nunca é negativo. Não conta enquanto o usuário está bloqueado, inativo ou pendente. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Não | `now()` | Quando o usuário foi criado; gravado em UTC. |
| `updated_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Não | `now()` | Última mudança no usuário. Um login conta; uma senha errada, só quando bloqueia o usuário. Gravado em UTC. Quem atualiza é a API, não um trigger: uma mudança feita à mão precisa atualizar também. |
| `is_pending` | `BOOLEAN` | `TINYINT(1)` | Não | `false` | Verdadeiro até o usuário ter uma senha, definida com um convite ou por um admin. Veja [Usuários sem senha](api-reference.pt-BR.md#usuários-sem-senha). |

## `refresh_tokens`

Uma linha por refresh token, que renova um login sem a senha e funciona uma vez só. Cada login cria um, e cada
renovação também. O próximo login do mesmo usuário apaga os que já expiraram. Os access tokens não ficam aqui nem em
nenhuma outra tabela: a API confere a assinatura deles.

| Coluna | PostgreSQL | MySQL | Pode ser vazio | Padrão | O que é |
|---|---|---|---|---|---|
| `token_hash` | `TEXT` | `VARCHAR(64)` | Não | - | SHA-256 do token. O token em si nunca é gravado. Chave primária: um token é sempre procurado pelo hash. |
| `user_id` | `UUID` | `BINARY(16)` | Não | - | Quem fez login; excluir o usuário apaga o token. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Não | - | O token para de funcionar neste momento; gravado em UTC. São `REFRESH_TOKEN_EXPIRE_DAYS` dias depois da criação. |
| `revoked_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Sim: nem usado, nem cancelado | - | Quando o token foi usado ou cancelado, vazio se nada disso aconteceu; gravado em UTC. Hoje, só uma renovação preenche. Um logout, uma senha nova, uma inativação e uma renovação de usuário bloqueado ou inativo apagam a linha; usar de novo um token renovado, numa renovação ou num logout, apaga todas as linhas do usuário dele; uma linha que uma versão mais antiga cancelou fica até expirar. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Não | `now()` | Quando o token foi criado; gravado em UTC. |

## `personal_access_tokens`

Uma linha por token pessoal, com o qual um programa chama a API em nome do dono. É o dono quem cria. Quando ele cria
outro, os expirados e os revogados dele são apagados. Ninguém tem mais de 20 funcionando.

| Coluna | PostgreSQL | MySQL | Pode ser vazio | Padrão | O que é |
|---|---|---|---|---|---|
| `id` | `UUID` | `BINARY(16)` | Não | `gen_random_uuid()`, só no PostgreSQL | UUID aleatório que identifica o token em listas e logs; não dá acesso a nada. Chave primária. |
| `user_id` | `UUID` | `BINARY(16)` | Não | - | O dono, em nome de quem o token age; excluir o usuário apaga o token. |
| `name` | `TEXT` | `VARCHAR(100)` | Não | - | Nome que o dono escolheu; pode repetir. De 1 a 100 caracteres. |
| `token_hash` | `TEXT` | `VARCHAR(64)` | Não | - | SHA-256 do token. O token em si nunca é gravado. Nunca há dois iguais. |
| `scope` | `TEXT` | `VARCHAR(16)` | Não | - | O que o token pode fazer: `read` só consulta, `read:write` também altera. O banco recusa qualquer outro valor. A API preenche com `read` quando nada é enviado. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Não | - | O token para de funcionar neste momento; gravado em UTC. De 1 a 365 dias depois da criação, ou 90 se o dono não disser. |
| `last_used_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Sim: nunca usado | - | Último uso, com até 5 minutos de atraso, vazio se nunca foi usado; gravado em UTC. Gravar em toda requisição faria de cada leitura uma escrita. |
| `revoked_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Sim: não cancelado | - | Quando o dono cancelou o token, vazio se não cancelou; gravado em UTC. Trocar a senha não cancela o token. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Não | `now()` | Quando o token foi criado; gravado em UTC. |

## `user_invites`

No máximo um convite por usuário sem senha, para ele definir a primeira. É um admin quem pede. A linha some quando o
convite é usado, quando outro o substitui, quando um admin define a senha e quando o usuário é inativado ou excluído. Um
convite expirado fica ali até uma dessas coisas acontecer.

| Coluna | PostgreSQL | MySQL | Pode ser vazio | Padrão | O que é |
|---|---|---|---|---|---|
| `user_id` | `UUID` | `BINARY(16)` | Não | - | Para quem é o convite; excluir o usuário apaga o convite. Chave primária, então ninguém tem dois. |
| `invite_hash` | `TEXT` | `VARCHAR(64)` | Não | - | SHA-256 do convite. O convite em si nunca é gravado. Nunca há dois iguais. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Não | - | O convite para de funcionar neste momento; gravado em UTC. São 24 horas depois da criação. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Não | `now()` | Quando o convite foi criado; gravado em UTC. |

## Índices e chaves estrangeiras

O MySQL chama toda chave primária de `PRIMARY`; o resto tem o mesmo nome nos dois.

| Índice | Em | Para quê |
|---|---|---|
| `users_pkey` | `users (id)` | Chave primária. |
| `users_email_key` | `users (lower(email))`, único | Encontra o usuário em um login e recusa um segundo com o mesmo e-mail, com maiúsculas ou não, mesmo que duas requisições cheguem juntas. |
| `users_role_idx` | `users (role)`, só no MySQL | Encontra os admins. Para conferir quem é o último admin, a API trava os admins, e o MySQL trava toda linha por onde passa: sem este índice, seriam todos os usuários. |
| `refresh_tokens_pkey` | `refresh_tokens (token_hash)` | Chave primária. |
| `refresh_tokens_user_id_idx` | `refresh_tokens (user_id)` | Encontra os tokens de um usuário, para cancelar ou apagar. |
| `personal_access_tokens_pkey` | `personal_access_tokens (id)` | Chave primária. |
| `personal_access_tokens_token_hash_key` | `personal_access_tokens (token_hash)`, único | Encontra o token de cada requisição. |
| `personal_access_tokens_user_id_idx` | `personal_access_tokens (user_id)` | Encontra os tokens de um usuário, para listar, contar ou apagar. |
| `user_invites_pkey` | `user_invites (user_id)` | Chave primária. |
| `user_invites_invite_hash_key` | `user_invites (invite_hash)`, único | Encontra o convite que alguém está aceitando. |

| Chave estrangeira | De | Para | Motivo |
|---|---|---|---|
| `refresh_tokens_user_id_fkey` | `refresh_tokens (user_id)` | `users (id)` | Não sobra sessão de um usuário que não existe mais. |
| `personal_access_tokens_user_id_fkey` | `personal_access_tokens (user_id)` | `users (id)` | Nenhum programa continua agindo em nome de um usuário que não existe mais. |
| `user_invites_user_id_fkey` | `user_invites (user_id)` | `users (id)` | Não sobra convite para um usuário que não existe mais. |

As três são `ON DELETE CASCADE`: excluir um usuário apaga essas linhas no mesmo comando.
