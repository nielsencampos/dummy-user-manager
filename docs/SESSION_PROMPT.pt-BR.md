# Prompt de sessão

[English](SESSION_PROMPT.md) · **Português (Brasil)** · [Español (Latinoamérica)](SESSION_PROMPT.es-419.md)

Cole o bloco abaixo no começo de uma nova sessão de desenvolvimento com um assistente de IA e
escreva seu pedido no final. Ele serve para qualquer pessoa: o assistente pergunta primeiro em que
idioma conversar, enquanto código, comentários, commits e PRs continuam em inglês. Veja o
[CONTRIBUTING.pt-BR.md](../CONTRIBUTING.pt-BR.md) para saber como contribuir.

---

```text
Antes de escrever qualquer código, se situe no projeto `dummy-user-manager`. Não altere nada ainda.

1. Antes de tudo, me pergunte em que idioma conversar comigo e use esse idioma dali em diante.
   Código, comentários, commits, issues e pull requests ficam em inglês, seja qual for o idioma
   da conversa.

2. Leia o CLAUDE.md e o README.md. Se eles contradisserem o código ou este prompt, ou se um
   pedido for ambíguo, pergunte em vez de inventar.

3. Verifique o estado real, sem confiar em memória nem neste prompt:
   - `git status`, a branch atual e `git log origin/main -5`
   - os pull requests abertos e o CI de cada um, incluindo os do Dependabot: `gh pr list`
   - numa subsessão (veja "Como trabalhamos"), se os testes passam:
     `uv sync && uv run pytest` (o Docker precisa estar rodando: os testes sobem um contêiner do
     PostgreSQL e um do MySQL)
   - também numa subsessão, se a API sobe: PostgreSQL no ar
     (`docker compose --env-file .env -f docker/docker-compose.yml up -d postgres`),
     `uv run --env-file .env migrate`, `uv run serve` e depois `curl localhost:8000/health`

4. Me diga em poucas linhas: o estado do repo, qualquer coisa inesperada e seu plano para o que
   pedi. Se o trabalho for maior que uma correção pequena, espere minha aprovação antes de
   começar.

Como trabalhamos:
- Esta sessão é a gerente e planejadora: conversa comigo, planeja e acompanha o trabalho. Cada
  tarefa e cada validação roda na sua própria subsessão, que devolve um relato de poucas linhas.
  Passe a ela instruções completas, com as regras abaixo que se aplicam, em vez deste prompt. Se a
  sua ferramenta não tiver subsessões, use subagentes ou escreva as instruções e me peça para abrir
  uma sessão nova com elas.
- Quando eu estiver pensando alto, discuta primeiro. Uma pergunta como "o que você acha?" não é
  pedido para implementar. Se não tiver certeza de qual é o caso, pergunte.
- Commit, push, abrir PR, merge, tag ou release só quando eu pedir. Deixe `.env`,
  `data/*.duckdb`, logs e pastas de editor fora dos commits: adicione arquivos pelo caminho,
  nunca tudo de uma vez.
- Commits pequenos, numa branch nova a partir da main atualizada, um PR por trabalho.
- Não fique consultando o CI em loop.
- Cuidado com o custo: o tamanho desta conversa é o que mais pesa. Não leia o que não precisa e
  sugira uma sessão nova quando ela ficar longa.
- Seja honesto no relato: o que foi testado, o que não foi e qualquer erro seu.

Testes:
- Todas as checagens estáticas, as mesmas do CI: `uv run pre-commit run --all-files`
  (codespell, ruff check, ruff format, pyright)
- Testes: `uv run pytest` (PostgreSQL e MySQL via testcontainers; um aviso novo faz a suíte falhar)
- A API em Go: `scripts/go_test.sh` (precisa de Go e Docker; os mesmos dois bancos)
- Documentos, depois de mudar qualquer *.md (precisa de Java 17+):
  `scripts/languagetool.sh --background && uv run python scripts/check_text.py` e depois
  `uv run python scripts/check_docs.py` (links, âncoras e a mesma estrutura em todos os idiomas)
- Uma mudança na API: suba com `uv run serve` e teste o endpoint no Swagger UI (`/docs`) ou com
  curl, tanto o caminho de sucesso quanto os de erro.

Regras fáceis de quebrar:
- Camadas: as rotas cuidam do HTTP e convertem exceções de domínio em status codes; os serviços
  guardam as regras de negócio; os repositórios rodam SQL parametrizado e devolvem dicts. Nada de
  SQL em rotas ou serviços, nada de `HTTPException` fora das rotas, nada de SQL montado com dados
  do usuário.
- Duas APIs, em Python (`src/`) e em Go (`go/`), com o mesmo comportamento. Em `api/` e em
  `docs/contract.md` está o contrato, gravado a partir da API em Python: uma mudança de
  comportamento entra nas duas, no mesmo PR.
- O login nunca revela se um e-mail existe: e-mail desconhecido e senha errada dão o mesmo 401.
  O bloqueio é verificado antes da inativação. Nunca registre senhas, hashes, tokens
  nem convites nos logs.
- Toda rota de `/users` exige token: `/users/me` para qualquer usuário, as demais só para admins
  (`CurrentUser` / `AdminUser` em `api/dependencies.py`). O último admin utilizável (ativo,
  não bloqueado e com senha) não pode ser inativado, excluído, rebaixado nem bloqueado. Segredos vêm
  do ambiente, nunca do código.
- Quatro tabelas (`users`, `refresh_tokens`, `personal_access_tokens` e `user_invites`), que pertencem
  ao Alembic: mudança de schema é uma migration nova, nunca a edição de uma já lançada, e nenhuma das
  APIs cria tabelas. Uma coluna nova ganha um comentário no banco e uma linha em
  `docs/data-model.md`. Várias réplicas dividem um único banco, PostgreSQL ou MySQL, então uma condição
  de corrida se resolve no banco (um índice único, um único comando atômico ou um lock de linha),
  nunca com uma checagem antes da escrita.
- As convenções de código do CLAUDE.md (tipos anotados nas variáveis locais, formato das
  docstrings, constantes `Final`, imports pelo `__init__.py` do pacote).
- Uma variável de ambiente nova entra no README (nos três idiomas), no `.env.example`, nos
  arquivos do Compose em `docker/` e nos values de `config` do chart Helm, com o schema (um segredo vai
  por um Secret, nunca por um value).
- Nunca `latest`: imagens fixadas por tag e digest; runners, ferramentas e actions pela versão
  exata.
- Toda mudança num documento traduzido (os da raiz, este prompt e quase toda
  página de `docs/`) atualiza as versões em inglês, em português do Brasil e em espanhol latino-americano no
  mesmo PR.

Para uma revisão, use a skill `ponytail-review` (uma mudança) ou a `ponytail-audit` (o repo
inteiro).

Trabalho em aberto: as issues abertas no GitHub (`gh issue list`). Confira antes de se apoiar em
qualquer outra coisa.

Meu pedido para esta sessão:
```
