# Arquitetura

[English](architecture.md) · **Português (Brasil)** · [Español (Latinoamérica)](architecture.es-419.md)

Como o projeto é montado e, principalmente, por quê. É para quem vai mexer no código, copiar uma ideia daqui ou decidir
que não precisa dela.

Acabou de chegar? Antes, [siga um login](tree.pt-BR.md#siga-um-login) pelos arquivos: leva dez minutos, e o resto desta página fica mais fácil depois.

A documentação se lê aqui e num site com busca, feito destes mesmos arquivos ([decisão 14](adr/0014-a-site-that-reads-the-texts-where-they-are.pt-BR.md)).

- [Objetivos e limites](#objetivos-e-limites) · [A visão geral](#a-visão-geral) · [As camadas](#as-camadas)
- [O que acontece numa requisição](#o-que-acontece-numa-requisição): login, refresh, troca de senha, uma chamada de tool do MCP
- [Dois bancos](#dois-bancos) · [Duas requisições ao mesmo tempo](#duas-requisições-ao-mesmo-tempo) · [Migrations](#migrations)
- [Segurança](#segurança) · [Onde roda](#onde-roda) · [O caminho até o banco](#o-caminho-até-o-banco)
- [Como sabemos que as duas APIs são iguais](#como-sabemos-que-as-duas-apis-são-iguais) · [Limites conhecidos](#limites-conhecidos)

## Objetivos e limites

O assunto é pequeno de propósito: pessoas, as senhas delas e dois papéis. O que o projeto mostra é tudo que fica em volta. Por
isso os objetivos são sobre comportamento, não sobre funcionalidades:

1. **As mesmas respostas, seja qual for a instalação.** Você escolhe a API (Python ou Go), o banco (PostgreSQL ou MySQL) e onde o
   banco roda. Quem chama não consegue distinguir uma combinação da outra.
2. **Certo mesmo quando duas requisições chegam juntas.** A API roda em várias cópias (réplicas), então nenhuma regra pode depender da memória de uma delas.
3. **Seguro por padrão.** Quem esquece de configurar alguma coisa fica com a versão fechada dela, não com a aberta.
4. **Fácil de ler.** Um jeito só de fazer cada coisa, poucas camadas, SQL à vista.

Não é um framework, nem um produto com suporte. Não tem frontend, cadastro público, envio de e-mail nem microsserviços. Os
motivos estão nas [decisões](adr/README.pt-BR.md), e saber se você precisa disso tudo é o assunto do [XOK](xok.pt-BR.md).

## A visão geral

Estes diagramas seguem o [modelo C4](https://c4model.com/), que desenha um sistema como um mapa: primeiro de longe, depois mais de perto. De
longe, há pessoas e programas de um lado, e um serviço de fora do outro.

```mermaid
flowchart LR
    admin(["Admin<br/>gerencia todos os usuários"])
    user(["Usuário<br/>edita o próprio perfil"])
    host["Host de IA, como o Claude Code<br/>age por uma pessoa"]
    dum["<b>Dummy User Manager</b><br/>usuários, senhas, papéis e tokens"]
    hibp["Pwned Passwords<br/>sabe quais senhas vazaram"]

    admin -->|"HTTPS"| dum
    user -->|"HTTPS"| dum
    host -->|"MCP, com um token pessoal"| dum
    dum -->|"5 caracteres de um hash SHA-1"| hibp
```

Um passo mais perto ficam as partes que rodam. Só uma API roda por vez, fora o minuto em que um deploy troca uma pela outra.

```mermaid
flowchart LR
    client(["Navegador, curl ou um programa"])
    host["Host de IA"]

    subgraph dum ["Dummy User Manager"]
        mcp["Servidor MCP, opcional<br/>Python"]
        subgraph api ["A API: escolha uma"]
            python["Python<br/>FastAPI"]
            go["Go<br/>net/http"]
        end
        migrate["migrate<br/>roda uma vez e termina<br/>Python, Alembic"]
        db[("PostgreSQL ou MySQL<br/>4 tabelas")]
    end

    hibp["Pwned Passwords"]

    client -->|"JSON por HTTP"| api
    host -->|"MCP"| mcp
    mcp -->|"JSON por HTTP"| api
    api -->|"SQL"| db
    migrate -->|"cria e muda as tabelas"| db
    api -->|"HTTPS"| hibp
```

- **A API** tem todas as regras. É a única parte que responde por elas.
- **O servidor MCP** deixa um assistente de IA usar a API ([MCP](https://modelcontextprotocol.io) é o protocolo para isso). É um cliente como qualquer
  outro: nunca encosta no banco, então não tem como pular uma regra ([decisão 8](adr/0008-mcp-server-is-a-client.pt-BR.md)).
- **O `migrate`** é o único que cria ou muda tabelas, seja qual for a API escolhida ([decisão 3](adr/0003-one-owner-for-the-schema.pt-BR.md)).

## As camadas

Por dentro, as duas APIs têm as mesmas camadas, e cada uma só conversa com a vizinha:

```mermaid
flowchart TB
    request(["Requisição HTTP"]) --> middleware["<b>Middleware</b><br/>cabeçalhos de segurança, tamanho do corpo, erros inesperados"]
    middleware --> routes["<b>Rotas</b><br/>quem pode chamar, o que entrou, qual status sai"]
    routes --> services["<b>Services</b><br/>as regras de negócio"]
    services --> repositories["<b>Repositories</b><br/>o SQL"]
    services --> clients["<b>Clients</b><br/>chamadas a outros serviços"]
    repositories --> engines["<b>Engines</b><br/>o que muda entre os bancos"]
    engines --> db[("Banco")]
```

| Camada | Python, em `src/dummy_user_manager/` | Go, em `go/internal/` | O que nunca entra ali |
|---|---|---|---|
| Middleware | [`api/middleware.py`](../src/dummy_user_manager/api/middleware.py) | [`api/middleware.go`](../go/internal/api/middleware.go) | Nada sobre usuários |
| Rotas | [`api/routes/`](../src/dummy_user_manager/api/routes), [`api/dependencies.py`](../src/dummy_user_manager/api/dependencies.py) | [`api/routes.go`](../go/internal/api/routes.go), [`api/api.go`](../go/internal/api/api.go) | SQL e regras de negócio |
| O que entra | [`schemas/`](../src/dummy_user_manager/schemas) | [`api/schemas.go`](../go/internal/api/schemas.go), [`api/validation.go`](../go/internal/api/validation.go) | Nada que precise do banco |
| Services | [`services/`](../src/dummy_user_manager/services) | [`service/`](../go/internal/service) | Status codes de HTTP e SQL |
| Clients | [`clients/`](../src/dummy_user_manager/clients) | [`client/`](../go/internal/client) | Regras de negócio |
| Repositories | [`repositories/`](../src/dummy_user_manager/repositories) | [`repository/`](../go/internal/repository) | HTTP, hash de senha, regras |
| Engines | [`db/engines/`](../src/dummy_user_manager/db/engines) | [`repository/engine.go`](../go/internal/repository/engine.go) e um arquivo por banco | Consultas que os dois compartilham |

Para que isso, num projeto deste tamanho? Porque cada camada responde a uma pergunta, e você sabe onde procurar. Um status code errado está nas
rotas. Um usuário que deveria ter sido apagado e não foi está nos services. E o teste de uma regra não precisa de HTTP.

As duas APIs só diferem onde as linguagens diferem:

- **Quem pode chamar uma rota.** Em Python, é o tipo de um parâmetro (`CurrentUser`, `AdminUser`). Em Go, é uma coluna da tabela de rotas. Nas duas,
  **uma rota que não diz nada fica fechada para tokens pessoais**: para abrir, alguém precisa escrever isso.
- **A transação.** Em Python, o objeto `Database` guarda a conexão atual, uma por thread. Em Go, a transação é um valor (`tx`) que a
  função recebe, e dá para ver no código o que participa dela.
- **Os erros.** Python lança exceções, e as rotas as transformam em status codes. Go as devolve como valores, e as rotas fazem o mesmo.

A única chamada que a API faz para a internet, ao Pwned Passwords, fica isolada em `clients/`, então os testes põem um de mentira no lugar e não precisam de rede.

O que são as tabelas e as colunas está no [modelo de dados](data-model.pt-BR.md), que um teste compara com o banco de verdade.

## O que acontece numa requisição

Antes da rota, toda requisição passa pelas mesmas checagens, na mesma ordem, que está no [contrato](contract.md#order-of-the-checks) (em inglês).

### Um login

A senha é guardada como um hash [bcrypt](https://pt.wikipedia.org/wiki/Bcrypt): uma conta lenta de propósito, uns 200 milissegundos, para que adivinhar saia caro. Esse passo
lento dá a forma do resto.

```mermaid
sequenceDiagram
    autonumber
    actor C as Cliente
    participant S as API
    participant D as Banco

    C->>S: POST /auth/token (e-mail, senha)
    S->>D: lê o usuário pelo e-mail
    Note over S: compara com bcrypt<br/>sem usar conexão
    alt senha errada, ou usuário que não existe
        S->>D: conta a falha
        opt a contagem chegou ao limite
            S->>D: trava os admins, depois o usuário, e o bloqueia,<br/>a não ser que seja o último admin que consegue entrar
        end
        S-->>C: 401, sempre igual
    else senha certa
        S->>D: abre a transação e trava a linha do usuário
        Note over S: ainda é o mesmo hash?<br/>nem bloqueado, nem inativo?
        S->>D: zera a contagem, guarda o hash<br/>do refresh token, commit
        S-->>C: 200, um access token e um refresh token
    end
```

- **Um e-mail desconhecido também roda o bcrypt**, contra um hash que não é de ninguém. Senão, uma resposta rápida diria "aqui ninguém tem esse e-mail".
- **Nenhuma conexão espera pelo bcrypt.** Cada cópia da API tem 10 conexões. Presas por 200 milissegundos cada, acabariam com 50 logins por segundo.
- **Por isso o usuário é lido duas vezes.** Entre a primeira leitura e a trava, alguém pode ter trocado a senha ou bloqueado o usuário. Quem decide é a segunda
  olhada, com a linha travada.
- **O estado só é contado a quem sabe a senha.** Dizer "usuário bloqueado" a qualquer outra pessoa confirmaria que a conta existe.

### Um refresh

O login devolve dois tokens. O **access token** vai em toda requisição e dura 15 minutos. O **refresh token** dura 7 dias (dá para mudar os dois) e
faz uma coisa só: é trocado por um novo par, uma vez. Se ele aparecer de novo, alguém tem uma cópia.

```mermaid
sequenceDiagram
    autonumber
    actor C as Cliente
    participant S as API
    participant D as Banco
    actor T as Ladrão, com uma cópia

    C->>S: POST /auth/refresh (token 1)
    S->>D: trava a linha do dono e revoga o token 1
    T->>S: POST /auth/refresh (token 1)
    Note over S,D: a segunda requisição espera a trava
    S->>D: guarda o token 2, commit
    S-->>C: 200, token 2
    S->>D: o token 1 já foi usado:<br/>apaga todos os deste usuário
    S-->>T: 401
    Note over C,T: o token 2 também parou de funcionar. Os dois precisam fazer login,<br/>e só um deles sabe a senha
```

A trava dura até o token 2 estar guardado. Sem ela, a requisição do ladrão poderia apagar tudo um instante *antes* de o token 2 existir, e
ele sobreviveria. Veja a [decisão 6](adr/0006-short-access-tokens-and-stored-refresh-tokens.pt-BR.md).

Um logout com o token 1, depois que ele foi trocado, também é um reuso, sob o mesmo lock. Senão, o ladrão trocaria a cópia primeiro, o
cliente faria logout com o token 1 e o esqueceria, e o token 2 seguiria para sempre, sem ninguém perceber.

### Uma troca de senha

```mermaid
sequenceDiagram
    autonumber
    actor C as Cliente
    participant S as API
    participant P as Pwned Passwords
    participant D as Banco

    C->>S: PUT /users/me/password (atual, nova)
    S->>D: de quem é o access token?
    Note over S: compara a senha atual<br/>com bcrypt
    alt senha atual errada
        S->>D: conta a falha e bloqueia no limite, como no login
        S-->>C: 400, sempre igual
    else senha atual certa
        S->>P: 5 primeiros caracteres<br/>do SHA-1 da nova
        P-->>S: todo hash vazado que começa assim
        Note over S: procura o resto aqui,<br/>depois faz o hash da nova
        S->>D: abre a transação e trava a linha do usuário
        Note over S: ainda é o mesmo hash antigo?<br/>nem bloqueado, nem inativo?
        S->>D: zera a contagem, guarda o hash,<br/>apaga os refresh tokens, commit
        S-->>C: 204
    end
```

- **Uma senha atual errada conta como um login errado.** Senão, quem roubasse um access token poderia chutar a senha até o token expirar. A
  requisição que bloqueia ainda recebe o `400`, e a seguinte, com o mesmo token, recebe `403`.

- **A senha nunca sai daqui.** Saem só 5 caracteres do SHA-1 dela, que milhares e milhares de senhas têm em comum.
- **Ou tudo, ou nada.** O novo hash e o fim das sessões antigas são uma transação só. Senha nova com as sessões antigas ainda vivas seria uma falsa sensação de segurança.
- **Apagados, e não marcados como usados.** Um celular que volta com um token de antes da troca só é recusado. Se aquilo parecesse uma cópia, a sessão nova também acabaria.
- **Se o Pwned Passwords não responder**, a senha é aceita, com um aviso no log ([decisão 10](adr/0010-the-breach-check-fails-open.pt-BR.md)).

### Uma chamada de tool do MCP

Uma pessoa pede ao assistente de IA que inative um usuário. O modelo decide chamar uma tool, mas **quem decide se acontece não é o modelo**.

```mermaid
sequenceDiagram
    autonumber
    actor P as Pessoa
    participant H as Host de IA (o modelo)
    participant M as Servidor MCP
    participant A as API

    P->>H: "Inative a Maria"
    H->>M: inactivate_user (o ID dela)
    M->>A: GET /users/{id}, com o token pessoal
    A-->>M: Maria, ativa
    M-->>H: uma pergunta para a pessoa
    H->>P: Inativar este usuário?<br/>Nome, e-mail, papel e estado
    P->>H: Aceitar
    H->>M: a resposta
    M->>A: GET /users/{id} de novo
    Note over M: ainda está como<br/>a pessoa viu?
    M->>A: PATCH /users/{id}/inactivate
    A-->>M: feito: a API conferiu o token,<br/>o papel e o último admin
    M-->>H: Maria, inativa
```

Nenhuma tool tem um argumento que signifique "a pessoa já disse sim". Se o host não consegue mostrar a pergunta, a tool recusa. E nenhuma tool mostra uma senha,
um convite ou um token, então o modelo nunca tem um na mão ([decisão 7](adr/0007-a-program-never-holds-a-login.pt-BR.md)).

## Dois bancos

O esquema da `DATABASE_URL` (`postgresql://` ou `mysql://`) escolhe o banco. Não existe uma segunda configuração que possa discordar dela.

As consultas são escritas uma vez só, para os dois. O que não dá para compartilhar fica atrás de uma interface, com um arquivo pequeno por banco: as **engines**
([decisão 2](adr/0002-one-sql-for-two-databases.pt-BR.md)). As diferenças que deram mais trabalho não estão na sintaxe:

| | PostgreSQL | MySQL | O que fazemos |
|---|---|---|---|
| Ler depois de esperar uma trava | Vê a linha nova | Por padrão, ainda pode ver a antiga | `READ COMMITTED` em toda conexão dos dois, seja qual for o padrão do servidor |
| Travar a linha de um usuário | `FOR NO KEY UPDATE` | `FOR UPDATE` | Os dois seguram quem quer escrever. O do MySQL também segura um token novo daquele usuário |
| Procurar os admins para travar | Trava as linhas que devolve | Trava todas as linhas que lê | Um índice em `role`, só no MySQL. Sem ele, travar os admins esperaria por qualquer login |
| Mudar uma tabela | Dá para desfazer | Vale na hora, sem volta | No MySQL, cada migration pode rodar de novo depois de parar no meio |
| `José` e `jose` | Diferentes | Iguais, por padrão | Uma collation que distingue os dois, como no PostgreSQL |
| Letras minúsculas | Dependem do locale | Têm regras próprias | Quem passa a busca para minúsculas é a API, não o banco |
| Um texto longo demais | Sem limite | Um limite por coluna | Nas colunas cabe tudo que a API aceita |

Poder escolher tem um preço, e estas linhas são parte dele. A maioria dos projetos deveria escolher um banco e ser feliz.

Para mudar depois, levando os dados: [o script para Compose](../README.pt-BR.md#com-o-docker-compose) e
[os passos para Kubernetes](switch-database-kubernetes.pt-BR.md). O motivo de a API parar enquanto isso está na [decisão 11](adr/0011-changing-databases-stops-the-api.pt-BR.md).

## Duas requisições ao mesmo tempo

Com várias cópias da API, duas requisições sobre o mesmo usuário podem rodar em duas máquinas. Uma checagem no código ("tem outro admin? Tem, pode seguir") não
vale nada: as duas podem checar antes de qualquer uma escrever. Por isso **toda corrida é decidida pelo banco**, o único lugar que todas as cópias têm em comum
([decisão 4](adr/0004-races-are-settled-in-the-database.pt-BR.md)).

| O que poderia dar errado | O que impede |
|---|---|
| Dois usuários com o mesmo e-mail | Um índice único. O código não checa antes: tenta, e o índice diz não |
| Dois admins removem um ao outro, e não sobra ninguém | Os dois travam todos os admins que conseguem entrar, sempre na mesma ordem. O segundo espera, olha de novo e recebe um 409 |
| Um login com a senha antiga, enquanto ela é trocada | Os dois travam a linha do usuário, e o login compara o hash de novo |
| Um refresh token usado duas vezes | A trava da linha do dono, e um `UPDATE` que só funciona num token que ainda vale |
| Várias senhas erradas ao mesmo tempo, para contar como uma | A conta é feita no próprio `UPDATE` |
| Duas pessoas usam o mesmo convite | A trava da linha do usuário. Quem chega primeiro apaga o convite |
| Mais de 20 tokens pessoais | A trava da linha do dono, antes de contar |

Três regras mantêm isso de pé:

1. **As travas têm ordem:** os admins que conseguem entrar, por ID, e depois a linha do usuário. Duas requisições que travam as mesmas coisas em ordens
   opostas esperam uma pela outra para sempre, o que se chama deadlock.
2. **Uma transação é uma função que pode rodar de novo.** Se um deadlock faz o banco encerrar uma, ela recomeça, em até 3 tentativas. Por isso
   não faz nada fora do banco: nem e-mail, nem HTTP, nem log de algo que já deu certo.
3. **Nada lento dentro dela.** O bcrypt e a chamada ao Pwned Passwords vêm antes da transação.

E cada trava tem um teste que **falha quando ela é removida**. Tiramos uma por uma para ter certeza: no MySQL, alguns testes continuavam passando,
porque as travas do próprio banco escondiam a que faltava. Esses testes foram reescritos.

## Migrations

Uma migration é um pequeno programa que leva as tabelas de uma versão para a próxima. Quem as roda é o Alembic, com SQL escrito por nós.

- **Antes da API, e nunca por ela.** No Kubernetes, o `migrate` roda num init container, um que precisa terminar antes de o principal do pod começar. No Compose, é um
  service que roda uma vez. A API só olha as tabelas, e a de Go se recusa a subir se elas não existem ou estão velhas.
- **Uma por vez.** Duas cópias que sobem juntas se revezam, por uma trava no banco.
- **Só acrescentar.** Durante um deploy, a versão antiga ainda roda nas tabelas novas. Então uma coluna nasce numa versão, e só uma versão posterior pode tirar o que ela substituiu.
- **No máximo 10 segundos atrás de uma tabela em uso.** Enquanto uma migration espera, todas as requisições esperam atrás dela. Depois disso ela para, com uma mensagem que diz o que procurar.

Para voltar a uma versão antiga, as tabelas precisam voltar antes, com a imagem da versão nova: a antiga não conhece as migrations novas. Os passos estão em
Atualizando, [com Docker](upgrading.pt-BR.md#da-3x-com-docker) e [com Helm](upgrading.pt-BR.md#da-3x-com-helm).

## Segurança

O README lista [o que é feito](../README.pt-BR.md#segurança) e o que é papel do ingress, a porta do cluster. As ideias por trás dessa lista:

- **Conte com algum vazamento.** Tokens e convites são guardados como hash, então uma cópia do banco não abre nenhuma sessão. Um access token morre em 15 minutos. Um token pessoal
  pode ser revogado, e não consegue criar outro nem definir uma senha.
- **Fale pouco.** Uma resposta só para todo login errado, e uma só para todo token ruim. O motivo vai para o log, e nenhum segredo vai junto.
- **Confira de novo.** O usuário é lido em toda requisição, então um bloqueio ou uma inativação vale na hora, e não quando o token expirar.
- **Nunca tranque o dono do lado de fora.** Cinco senhas erradas bloqueiam uma conta, menos a do último admin que consegue entrar. Senão, qualquer um que soubesse o e-mail
  dele poderia fechar o sistema ([decisão 5](adr/0005-the-last-admin-is-never-blocked.pt-BR.md)).
- **A rede também é fechada.** Cada pod só alcança o que precisa, e um script prova isso: tenta o que deveria falhar, depois apaga as políticas e vê
  funcionar ([decisão 12](adr/0012-one-database-pod-and-tested-policies.pt-BR.md)).
- **Nada muda sozinho.** Imagens por digest, actions por commit, ferramentas por versão exata.
- **Ninguém contorna as checagens.** Nem o dono do repositório faz merge com uma delas vermelha ([decisão 13](adr/0013-nobody-bypasses-the-main-branch.pt-BR.md)).

## Onde roda

### Uma máquina, com Compose

```mermaid
flowchart LR
    you(["Você"])
    subgraph machine ["Sua máquina"]
        subgraph compose ["Docker Compose"]
            api["api<br/>Python ou Go<br/>porta 8000"]
            migrate["migrate<br/>roda antes e termina"]
            mcp["mcp, opcional<br/>porta 8001, só nesta máquina"]
            db[("postgres ou mysql<br/>só nesta máquina")]
            volume[/"volume com os dados"/]
        end
    end
    external[("ou um banco<br/>em outro lugar")]

    you --> api
    you --> mcp
    mcp --> api
    migrate --> db
    api --> db
    db --- volume
    api -.-> external
```

Três linhas no `.env` escolhem as partes, e um comando sobe tudo: veja [Rodando com Docker](../README.pt-BR.md#rodando-com-docker). A ordem é fixa:
o banco responde, o `migrate` termina bem, e só então a API sobe.

### Um cluster, com o banco dentro

```mermaid
flowchart TB
    people(["Pessoas e programas"])
    ingress["Ingress, por sua conta<br/>HTTPS e limite de requisições"]

    subgraph ns ["Namespace, com Pod Security: restricted"]
        service["Service"]
        subgraph pods ["Dois pods da API"]
            init["init container: migrate"]
            api["API, Python ou Go"]
            init -.->|"depois"| api
        end
        mcp["Servidor MCP, opcional<br/>dois pods"]
        db[("PostgreSQL ou MySQL<br/>um pod, um volume")]
        secrets[/"Secrets: a chave de assinatura,<br/>a senha do banco"/]
    end
    hibp["Pwned Passwords"]

    people --> ingress
    ingress --> service --> api
    ingress --> mcp --> service
    api --> db
    init --> db
    api -->|"só a 443"| hibp
    secrets -.-> pods
```

- **Dois pods da API**, para que ninguém note um deploy ou a perda de um deles. Um pod novo precisa estar pronto antes de um antigo sair, e o que sai ainda
  responde por 5 segundos: sem isso, algumas requisições se perdiam a cada deploy.
- **Um pod do banco.** Dois pediriam replicação, failover e backup, trabalho de um serviço gerenciado ou de um operator. Se esse pod para, o
  sistema para junto. Para uma demonstração, tudo bem. Para algo sério, existe a próxima visão.
- **Duas checagens de saúde.** `/health` diz que o processo está vivo, e o Kubernetes reinicia quem falha nela. `/health/ready` pergunta ao banco, e quem
  falha nela só deixa de receber tráfego: reiniciar não traria o banco de volta.

### Uma nuvem gerenciada: EKS com RDS, como referência

> Esta visão **nunca foi instalada na AWS**. O chart foi testado num cluster local, com bancos fora dele, por TLS. O [guia de EKS e RDS](eks-rds.pt-BR.md) tem os passos e diz o que veio
> da documentação da AWS.

```mermaid
flowchart TB
    people(["Pessoas e programas"])
    subgraph vpc ["VPC"]
        alb["Load balancer<br/>HTTPS, certificado, limite de requisições"]
        subgraph eks ["EKS"]
            subgraph pod ["Pods da API, 2 ou mais"]
                init["init container: migrate"]
                api["API, Python ou Go"]
                init -.->|"depois"| api
            end
            secrets[/"Secrets: a URL com a senha,<br/>a CA do RDS, a chave de assinatura"/]
            policy{{"NetworkPolicy<br/>entra: 8000<br/>sai: DNS, banco, HTTPS"}}
        end
        sg{{"Security group do RDS<br/>entra: 5432 ou 3306, vindo do cluster"}}
        rds[("RDS, um primário<br/>PostgreSQL ou MySQL")]
        nat["NAT gateway"]
    end
    hibp["Pwned Passwords"]

    people --> alb --> api
    secrets -.-> pod
    pod --> policy
    policy -->|"TLS, nome conferido"| sg --> rds
    policy -->|"443"| nat --> hibp
```

**O que cresce com mais pods:** o que a API faz sozinha. Quase tudo é bcrypt, então mais pods aguentam mais logins ao mesmo tempo.

**O que não cresce:**

- **O banco.** Toda leitura e toda escrita vão para o único primário. Mais pods só levam mais trabalho até ele.
- **As conexões.** Cada pod abre até 10. Dez pods são 100, que é tudo o que o PostgreSQL aceita por padrão, antes de qualquer outra pessoa se conectar.
- **A busca por parte de um nome.** `%ana%` lê a tabela inteira, já que um índice só ajuda quando se sabe o começo. Com muitos milhares de usuários, precisa de outro tipo de índice.

**O lugar dele em algo maior:** um serviço que guarda contas para quem cuida delas. Outros sistemas o chamariam com um token pessoal cada um. Não é um login para outras
aplicações ("entrar com..."): para isso há provedores de OpenID Connect, prontos e melhores nisso.

## O caminho até o banco

Com um banco externo, o problema mais comum não está no código: está no caminho. Uma conexão só funciona quando **todas** as portas
se abrem, e a maioria falha do mesmo jeito: em silêncio.

```mermaid
flowchart TB
    pod["Pod da API"] --> dns["1. O nome resolve"]
    dns --> route["2. Há uma rota, de ida e de volta"]
    route --> policy["3. A NetworkPolicy deixa sair"]
    policy --> firewall["4. O firewall deixa entrar"]
    firewall --> tls["5. O certificado é confiável"]
    tls --> login["6. O usuário pode entrar"]
    login --> db[("Banco")]
```

**Comece por aqui.** Este comando confere as quatro primeiras de uma vez, de dentro da rede do próprio pod. Funciona mesmo com o pod parado em `Init`:

```bash
pod=$(kubectl -n dummy-user-manager get pod -o name \
  --selector app.kubernetes.io/component=api | head -n 1)
kubectl -n dummy-user-manager debug --quiet "$pod" --container=way-1 --profile=restricted \
  --image=ghcr.io/nielsencampos/dummy-user-manager:4.0.1 -- python -c "
import socket
host, port = 'db.example.com', 5432
for address in {found[4][0] for found in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}:
    try:
        socket.create_connection((address, port), 5)
        print(address, 'open')
    except OSError as error:
        print(address, type(error).__name__)"
sleep 10
kubectl -n dummy-user-manager logs "$pod" --container=way-1   # para repetir, use outro nome
```

| Ele diz | Quer dizer | Vá para |
|---|---|---|
| `gaierror` | O nome não resolve | Passo 1 |
| `TimeoutError` | Ninguém respondeu: algo no caminho descarta os pacotes | Passos 2, 3 e 4 |
| `OSError`, ao lado de um endereço IPv6 | O pod não tem IPv6 | Nada a fazer, se houver também um IPv4 |
| `ConnectionRefusedError` | Uma máquina respondeu, e nada escuta naquela porta | O endereço e a porta |
| `open` | A rede está boa | Passos 5 e 6 |

### A lista para conferir

Vistos da API, os passos 2 a 4 são iguais: uma conexão que não anda. Por isso, confira na ordem, cada um com o seu comando.

1. **O nome, e para onde ele aponta.** O comando acima mostra o endereço. É o privado? Uma nuvem pode dar um endereço público para quem está fora da rede dela, e um privado
   para quem está dentro. É IPv4 ou IPv6, e a rede do pod tem esse?
2. **A rota.** As duas redes precisam ser a mesma, ou estar ligadas por um peering, um *transit gateway*, uma VPN ou um *private endpoint*, com rota **dos dois lados**: a resposta também
   precisa achar o caminho de volta. No nó, `ip route get <endereço>` diz para onde iria um pacote.

   Depois procure **duas redes com os mesmos endereços**. Se o Docker ou o cluster usa uma faixa que também existe do outro lado da VPN, os pacotes ficam dentro e nunca saem. O Docker pega
   a `172.17.0.0/16` e as faixas seguintes, e as ferramentas de Kubernetes costumam pegar as delas em `10.0.0.0/8`. Para ver as que estão em uso:

   ```bash
   ip route                                                      # o que esta máquina conhece
   docker network inspect $(docker network ls -q) \
     -f '{{.Name}} {{range .IPAM.Config}}{{.Subnet}} {{end}}'    # as redes do Docker
   kubectl get nodes -o jsonpath='{.items[*].spec.podCIDR}'      # os pods, em muitos clusters
   ```

   Para escolher outras: `default-address-pools` no `daemon.json` do Docker, `networks` num arquivo do Compose, e as faixas dos pods e dos services **quando o cluster é criado**. Depois é tarde.

   > Uma história real: alguém subiu uma stack do Compose num servidor, a rede nova pegou a mesma faixa pela qual as pessoas chegavam àquele servidor, e ele sumiu da
   > rede. Estava ligado e saudável, e ninguém conseguia entrar para consertar.
3. **A NetworkPolicy, que deixa o pod sair.** `externalDatabase.cidrs` precisa conter o endereço do passo 1, e `externalDatabase.port` é 5432 ou 3306, se você não disser outra.
   `kubectl -n dummy-user-manager get networkpolicy dummy-user-manager -o yaml` mostra o que vale agora.
4. **O firewall do banco, ou o security group dele, que deixa o pod entrar.** Vindo de qual endereço? O banco pode ver o do pod, o do nó ou o de um NAT. Quem conta é o log do
   firewall, ou um teste feito do próprio nó.
5. **O TLS.** O certificado precisa vir da CA que está no Secret e ter o mesmo nome da URL. De uma máquina que chega lá (para o MySQL, `-starttls mysql` e 3306):

   ```bash
   openssl s_client -starttls postgres -connect db.example.com:5432 \
     -CAfile ca.pem -verify_hostname db.example.com -brief </dev/null
   ```

   O que você quer ver é `Verification: OK`. Se a porta está aberta e isto trava, desconfie do tamanho dos pacotes numa VPN ou num túnel (o MTU): o certificado é a primeira coisa grande a passar.
6. **O usuário.** A senha certa não basta: o MySQL prende um usuário ao lugar de onde ele se conecta (`'dum'@'10.0.%'`), e o PostgreSQL tem uma lista de quem pode vir de onde, o `pg_hba.conf`.

**De quem é cada um?** O chart faz o passo 3 e entrega a CA do passo 5. Os outros são de quem cuida da rede e do banco. O log do `migrate` ajuda: `Database not ready yet`
a cada 6 segundos é ninguém respondendo (passos 2 a 4), e a cada segundo é um servidor que recusa (5 ou 6).

Dois atalhos que nunca valem a pena: um banco com endereço público, e uma porta aberta para `0.0.0.0/0` ou para o gêmeo dele no IPv6, `::/0`. Eles fazem o problema sumir, e o banco vai junto.

## Como sabemos que as duas APIs são iguais

Pense em duas cozinhas e um cardápio. A API em Python e a API em Go são as cozinhas. O cardápio é o [`api/openapi.yaml`](../api/openapi.yaml): o que dá para pedir. Mas um cardápio
não conta o gosto do prato, então também há uma degustação: [mais de 1.400 requisições](../api/cases), cada uma com a resposta exata.

1. **As respostas foram gravadas da API em Python**, nunca escritas à mão. Se ela muda, um teste falha.
2. **A API em Go precisa dar as mesmas**, nos dois bancos: status, cabeçalhos e corpo, até a mensagem de uma vírgula fora do lugar no JSON.
3. **O que uma resposta não mostra** está no [contrato](contract.md) e em testes próprios: o que é guardado, o que vai para o log, quais travas são usadas. Senhas, tokens e convites feitos por uma API são usados na outra.
4. **A suíte de QA passeia pelas duas como uma pessoa faria**, no navegador também, nas quatro combinações, por TLS e nas imagens finais.
5. **E uma vez com as duas rodando ao mesmo tempo num banco só**, como num deploy que troca uma pela outra.

Valeu a pena? Gravar as respostas achou dois bugs na API em Python antes de existir uma linha de Go. A história está no [XOK](xok.pt-BR.md#o-que-cada-exagero-achou).

## Limites conhecidos

Não existe solução sem falhas. Este projeto faz o possível para evitar cada uma, encontrar cedo as que escaparem e limitar o estrago. As que conhecemos estão escritas aqui.

| | Com o quê |
|---|---|
| **Evitar** | Travas no banco, o contrato, versões fixadas |
| **Encontrar cedo** | Testes nos dois bancos, a checagem de readiness, uma revisão de cada mudança antes do merge |
| **Limitar o estrago** | Políticas de rede, tokens curtos, um admin que sempre consegue entrar, nenhum segredo no log |

O que conhecemos, e ficou como está:

- **Um banco só, sem failover e sem backup nosso.** No cluster, é um pod. Para qualquer coisa que importe, use um serviço gerenciado.
- **Um logout não mata o access token**, que funciona até expirar, em no máximo 15 minutos. Bloquear ou inativar o usuário, sim, corta na hora.
- **O último admin pode ser atacado por tentativa e erro**, já que nunca é bloqueado. O que atrasa o ataque é o bcrypt e o limite de requisições no ingress, que a API não tem e você precisa configurar.
- **Muitas requisições ao mesmo tempo podem encher a memória** de um pod pequeno, mesmo curtas e sem login. O limite para isso também fica no ingress.
- **A API em Python espera para sempre por um cliente que nunca termina a requisição.** A de Go desiste depois de um minuto. O proxy na frente precisa desistir também.
- **Uma senha vazada passa quando o Pwned Passwords não responde.**
- **As políticas de rede filtram por endereço, não por nome.** "HTTPS para a internet" é mais largo do que "HTTPS para o Pwned Passwords". Dá para [apertar](infrastructure.pt-BR.md#como-apertar-a-saída-da-api).
- **O servidor MCP não tem como saber quem clicou.** Se um host responde à pergunta sozinho, o servidor não percebe. E quem tem um token `read:write` pode chamar a API sem pergunta nenhuma.
- **Mudar para o outro banco exige parar a API**, por segundos ou minutos, conforme o tamanho.
- **Há logs, e mais nada para acompanhar o que acontece:** nem métricas, nem traces, nem uma tabela de quem mudou o quê.
- **Nunca testados:** a AWS e qualquer outra nuvem, MariaDB, MySQL 8.4 e anteriores. O PostgreSQL 18 passou nos testes uma vez, e só o 19 é testado a cada mudança.

Se você achar outro, [conte para a gente](../SECURITY.pt-BR.md) em particular quando for de segurança, e numa issue quando não for.
