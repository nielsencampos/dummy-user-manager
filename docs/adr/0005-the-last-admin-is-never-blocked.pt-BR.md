# 5. O último admin nunca é bloqueado

[English](0005-the-last-admin-is-never-blocked.md) · **Português (Brasil)** · [Español (Latinoamérica)](0005-the-last-admin-is-never-blocked.es-419.md)

**Aceita**, para a 4.0.0 · [Todas as decisões](README.pt-BR.md)

## A situação

Cinco senhas erradas seguidas bloqueiam uma conta, até um admin desbloquear. Mas e se ela for a do único admin? Qualquer um que soubesse o e-mail dele poderia fechar o sistema em poucos segundos, sem senha nenhuma.

## As opções

| | Nunca bloquear o último admin | Bloquear por alguns minutos |
|---|---|---|
| A regra | Um login errado conta, e nunca bloqueia o último admin que consegue entrar | Todo bloqueio acaba sozinho |
| Fecha o buraco? | Sim: um admin sempre consegue entrar | Em parte: cinco senhas erradas a cada poucos minutos o deixam de fora |
| O custo | Nenhuma coluna ou configuração nova | Uma data, uma configuração, e "bloqueado" muda de sentido nas duas APIs |
| O lado fraco | Essa conta pode ser atacada por tentativas, sem limite | Todas podem, devagar |

## A decisão

Nunca bloquear o último. "Último" conta só quem consegue mesmo entrar: ativo, não bloqueado e com senha. A mesma regra se recusa a apagar, inativar ou rebaixar esse admin.

## O que custa e o que dá

- **Sempre existe uma entrada.** Sem restaurar backup, sem mexer à mão no banco.
- **As tentativas nessa conta não têm limite na API.** O bcrypt deixa cada uma lenta, as regras de senha deixam o caminho longo, e um aviso vai para o log. O limite de verdade é papel do ingress, e quem instala precisa configurá-lo.
- **Contar exige uma trava em todos os admins**, para que dois sob ataque não sejam bloqueados no mesmo instante.
- Com dois admins ou mais, todos menos um ainda podem ser bloqueados. O que sobra desbloqueia os outros.
