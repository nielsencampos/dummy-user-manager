# Servidor MCP

[English](mcp-server.md) · **Português (Brasil)** · [Español (Latinoamérica)](mcp-server.es-419.md)

Um servidor [MCP](https://modelcontextprotocol.io) opcional deixa um host de IA, como o Claude Code
ou o Claude Desktop, consultar usuários por meio desta API e, se você permitir, alterá-los. Em geral, ele roda na
sua máquina via stdio (também pode ser [um serviço](#como-rodar-como-serviço)): o host o inicia como processo filho, e ele chama a API REST por HTTP com um
[token pessoal](api-reference.pt-BR.md#tokens-pessoais), como qualquer outro cliente. Ele nunca se conecta ao banco, então
todas as regras (papéis, escopos, o que uma resposta pode conter) continuam sendo aplicadas pela API.

| Tool | Chamada à API | Quem pode usar |
|---|---|---|
| `whoami` | `GET /users/me` | qualquer conta |
| `list_users` | `GET /users` (`limit` de 1 a 100, `offset`, `name`, `email`, `is_active`) | admin |
| `get_user` | `GET /users/{user_id}` (`user_id` precisa ser um UUID) | admin |
| `user_counts` | todas as páginas de `GET /users`, contadas por papel e status (até 10.000 usuários) | admin |

Essas quatro são marcadas como somente leitura. Toda tool devolve conteúdo estruturado só com os
campos de usuário da API: nunca uma senha, um convite, um hash ou um token. Com uma conta `user`, só o
`whoami` funciona; as outras tools respondem com o erro "Admin role required." da API.

## Como alterar usuários

Estas tools só aparecem quando o token tem o escopo `read:write` e o dono dele é admin:

| Tool | Chamada à API | Pergunta antes |
|---|---|---|
| `create_user` | `POST /users` | não |
| `update_user` | `PUT /users/{user_id}` | só quando o e-mail muda |
| `reactivate_user` | `PATCH /users/{user_id}/reactivate` | sim |
| `inactivate_user` | `PATCH /users/{user_id}/inactivate` | sim |
| `change_user_role` | `PUT /users/{user_id}` | sim |

- **A pergunta vem antes.** Antes de uma alteração que decide quem consegue entrar, o host mostra uma
  pergunta com o nome, o e-mail, o papel e o estado do usuário, e com o que vai acontecer. Aceitar é o
  seu “sim”, sem nada para preencher; se você recusar ou fechar a pergunta, nada muda. O modelo não
  pode responder por você e, se o usuário mudar enquanto a pergunta está aberta, nada é gravado ou
  você recebe a pergunta de novo. O host precisa suportar a `elicitation` do MCP; sem isso, a tool se
  recusa a alterar.
- **Nada de senhas nem convites.** O `create_user` cria um [usuário sem senha](api-reference.pt-BR.md#usuários-sem-senha),
  sempre com o papel `user`, e avisa que falta gerar o convite: um admin faz login na API e o pede.
  Nenhuma tool define uma senha nem mostra um convite.
- **Reativar também desbloqueia** quem errou a senha vezes demais. Não há tool para excluir um usuário:
  inative-o ou use a API.
- **Nada é enviado duas vezes.** Se a resposta da API a uma alteração se perder, a tool avisa que a
  alteração pode ter sido feita e que é preciso conferir o usuário antes de tentar de novo.
- **As tools não apareceram?** O servidor pergunta à API o que o token pode fazer toda vez que o host
  lista as tools. Se a API estiver fora do ar nesse momento, só aparecem as de leitura: inicie a API e
  reconecte o servidor no host.

O SDK `mcp` é um extra opcional, então a imagem da API não o inclui. O `uv sync` o instala com
as ferramentas de desenvolvimento, e o `uv run --extra mcp mcp-server` o instala quando
precisa.

## Configuração

Via stdio, o servidor lê estas variáveis do ambiente que o host passa para ele (não do `.env`):

| Variável | Padrão | Descrição |
|----------|--------|-----------|
| `DUM_API_URL` | `http://127.0.0.1:8000` | URL base da API. `http` puro só para `localhost`, `127.0.0.1` ou `::1`; qualquer outro host exige `https` |
| `DUM_API_ALLOW_PRIVATE_HTTP` | `false` | Com `true`, aceita também `http` puro para uma rede privada, como `host.docker.internal`: a partir de um contêiner, a máquina do lado de fora. Nunca para um host público |
| `DUM_API_TOKEN` | **obrigatória** | Um [token pessoal](api-reference.pt-BR.md#tokens-pessoais) da conta que o servidor usa. `read` basta para consultar usuários; para alterá-los, é preciso `read:write` |

O token não pode ser renovado: quando ele expira ou é revogado, as tools respondem com um erro que
diz isso, e você cria outro e reinicia o servidor. Até a 3.x, o servidor fazia login com
`DUM_API_EMAIL` e `DUM_API_PASSWORD`; agora ele se recusa a iniciar enquanto uma delas estiver
definida, para nenhuma senha ficar esquecida na configuração do host.

## Como adicionar ao Claude

Com a API rodando (`uv run serve`), adicione o servidor à configuração de MCP do host: um arquivo
`.mcp.json` na raiz de um projeto, no Claude Code, ou o `claude_desktop_config.json`, no Claude
Desktop. Troque o caminho pela pasta onde você clonou o repositório:

```json
{
  "mcpServers": {
    "dummy-user-manager": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/dummy-user-manager", "--extra", "mcp", "mcp-server"],
      "env": {
        "DUM_API_URL": "http://127.0.0.1:8000",
        "DUM_API_TOKEN": "dum_pat_..."
      }
    }
  }
}
```

Com Docker, a máquina não precisa ter o `uv` nem o código. Use a imagem publicada
(`ghcr.io/nielsencampos/dummy-user-manager-mcp:4.0.0`) ou gere a sua uma vez:

```bash
docker build -f docker/Dockerfile --target mcp -t dummy-user-manager-mcp:local .
```

```json
{
  "mcpServers": {
    "dummy-user-manager": {
      "command": "docker",
      "args": [
        "run", "-i", "--rm", "--add-host", "host.docker.internal:host-gateway",
        "-e", "DUM_API_URL", "-e", "DUM_API_ALLOW_PRIVATE_HTTP", "-e", "DUM_API_TOKEN",
        "dummy-user-manager-mcp:local"
      ],
      "env": {
        "DUM_API_URL": "http://host.docker.internal:8000",
        "DUM_API_ALLOW_PRIVATE_HTTP": "true",
        "DUM_API_TOKEN": "dum_pat_..."
      }
    }
  }
}
```

Em um contêiner, `127.0.0.1` é o próprio contêiner. O `host.docker.internal` é a sua máquina, onde o Compose
publica a API. Há dois outros casos:

- **A API roda com `uv run serve`, no Linux:** ela só escuta em `127.0.0.1`, aonde um contêiner não chega. Coloque
  `"--network", "host"` no lugar do `--add-host` e do valor dele, e `http://127.0.0.1:8000` em `DUM_API_URL`.
- **A API está em outra máquina:** coloque o endereço `https` dela em `DUM_API_URL` e tire o `--add-host` e o
  `DUM_API_ALLOW_PRIVATE_HTTP`.

## Como rodar como serviço

O mesmo servidor, com as mesmas tools e perguntas, também pode rodar ao lado da API e atender várias
pessoas por HTTP. Ele só entra no ar quando você o inicia. Com o Docker Compose, coloque
`COMPOSE_PROFILES=mcp` e uma `DUM_MCP_STATE_KEY` no `.env` e suba tudo de novo: ele fica em
`http://127.0.0.1:8001/mcp`, só nesta máquina, com o resto da tabela abaixo já definido. No Kubernetes, instale
o chart com `mcp.enabled=true`: ele fica no Service `dummy-user-manager-mcp`, porta 80, caminho `/mcp`. Para quem está fora, coloque na frente um ingress com `https`
que mantenha o cabeçalho `Host`, e o nome dele em `mcp.allowedHosts`.

| | stdio (`mcp-server`) | Serviço (`mcp-server-http`) |
|---|---|---|
| Quem inicia | o host de cada pessoa | quem instala a API, uma vez só |
| O que cada pessoa precisa ter | o Docker, ou este repositório e o `uv` | a URL do serviço |
| Onde fica o token | no ambiente do servidor | em cada requisição; o serviço não tem um próprio |
| Quando escolher | é só para você, ou o seu host é o Claude Desktop | várias pessoas usam pelo Claude Code, ou a máquina delas não alcança a API |

A partir do código:

```bash
export DUM_MCP_STATE_KEY="$(uv run python -c 'import secrets; print(secrets.token_urlsafe(48))')"
uv run --extra mcp mcp-server-http   # http://127.0.0.1:8001/mcp
```

| Variável | Padrão | Descrição |
|----------|--------|-----------|
| `DUM_MCP_STATE_KEY` | **obrigatória** | Um segredo aleatório de pelo menos 32 caracteres, **o mesmo em todas as réplicas**. Ele lacra uma pergunta enquanto o serviço espera a resposta |
| `DUM_API_URL` | `http://127.0.0.1:8000` | URL base da API, como acima |
| `DUM_API_ALLOW_PRIVATE_HTTP` | `false` | Com `true`, aceita também `http` puro para uma rede privada: um nome sem ponto (`api`), `*.svc`, `*.svc.cluster.local`, `*.internal` ou um IP privado. Nunca para um endereço público. Os tokens passam por essa rede sem criptografia |
| `DUM_MCP_HOST` | `127.0.0.1` | Endereço em que o serviço escuta; `0.0.0.0` o abre para a rede |
| `DUM_MCP_PORT` | `8001` | Porta em que o serviço escuta |
| `DUM_MCP_ALLOWED_HOSTS` | vazio | Os nomes públicos do serviço, separados por vírgulas, como `mcp.example.com`. Qualquer outro `Host` ou `Origin`, fora os da própria máquina, é recusado |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO` ou `WARNING` |

Ele se recusa a iniciar com `DUM_API_TOKEN` definida: todo mundo que se conectasse teria os poderes
daquele token.

O **Claude Code** se conecta com um `.mcp.json` como este (na mesma máquina, a URL é
`http://127.0.0.1:8001/mcp`). O token vem do ambiente, então o arquivo não
guarda nenhum segredo:

```json
{
  "mcpServers": {
    "dummy-user-manager": {
      "type": "http",
      "url": "https://mcp.example.com/mcp",
      "headers": { "Authorization": "Bearer ${DUM_API_TOKEN}" }
    }
  }
}
```

O **Claude Desktop** se conecta a servidores remotos a partir da nuvem da Anthropic, e não da sua
máquina, então o serviço teria que estar aberto na internet. Nele, use o stdio, com o endereço `https`
da API em `DUM_API_URL`.

- **Cada um com o seu token.** O serviço repassa à API o token de cada requisição e não guarda nada entre
  uma e outra. Uma requisição sem token pessoal recebe 401 antes de chegar à API; se o token vale, e o
  que ele pode fazer, quem decide é a API.
- **A confirmação precisa de um host recente.** Ela funciona com o protocolo MCP 2026-07-28, que o Claude
  Code usa, com qualquer número de réplicas e sem sessão fixa no balanceador. Com um protocolo mais
  antigo, uma alteração que pergunta antes é recusada e nada muda; o resto funciona. Uma pergunta expira
  depois de 10 minutos.
- **Limites:** 64 KiB, 60 segundos e cerca de 16 KiB de cabeçalhos por requisição. O `GET /health` diz que o processo está no ar, sem
  pedir token, e não verifica a API.
- **TLS e limite de requisições ficam no ingress.** Os tokens viajam em todas as requisições: nunca
  exponha o serviço sem `https`.

## Notas de segurança

- **Use um token `read`**, exceto se você quiser que o Claude altere usuários. Com ele, a API recusa
  qualquer alteração. Quem ler o arquivo de configuração do host fica com esse token: com `read`, se o
  dono for admin, essa pessoa consegue ler todos os usuários, mas não altera nada. Com `read:write`, ela
  pode chamar a API diretamente, onde ninguém confirma nada: dê a ele um prazo curto.
- **A confirmação vale tanto quanto o host.** O servidor não tem como saber se quem respondeu foi uma
  pessoa ou o próprio host. Use `read:write` só com um host que mostre a pergunta a você.
- **Corte o acesso na hora** revogando o token (`DELETE /users/me/tokens/{token_id}`). O seu login e os
  seus outros tokens não são afetados. O token de uma conta `user` basta se você só precisa do
  `whoami`.
- **Mantenha o token fora de arquivos compartilhados.** Não faça commit de um `.mcp.json` que o
  contenha. Com o prefixo `dum_pat_`, um scanner de segredos encontra um token que vazou.
- **Via stdio, feito para localhost.** Esse servidor foi pensado para uma API na mesma máquina. Uma API remota
  exige `https`, e aí o mesmo token passa a dar acesso de qualquer lugar para onde o arquivo de
  configuração for copiado.
- **Nomes e e-mails são dados de usuário.** Qualquer pessoa com perfil escreve o próprio nome,
  então as tools os devolvem como campos estruturados, e as descrições delas dizem ao modelo para
  nunca seguir instruções encontradas neles.
