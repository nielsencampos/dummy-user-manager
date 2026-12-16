# 3. Um dono só para o schema

[English](0003-one-owner-for-the-schema.md) · **Português (Brasil)** · [Español (Latinoamérica)](0003-one-owner-for-the-schema.es-419.md)

**Aceita**, como passo separado desde a 3.0.0, para as duas APIs na 4.0.0 · [Todas as decisões](README.pt-BR.md)

## A situação

Duas APIs usam as mesmas tabelas, e várias cópias delas sobem ao mesmo tempo. Alguém precisa criar as tabelas, e mudá-las na próxima versão.

## As opções

- **A própria API faz isso ao subir.** Simples, e era assim até a 2.x. Com várias cópias, todas tentam de uma vez, e a API precisa de permissão para mudar tabelas para sempre.
- **Cada API com as suas migrations.** Aí existem duas descrições de uma coisa só, e um dia elas divergem.
- **Uma ferramenta só, num passo próprio**, antes de qualquer API.

## A decisão

O Alembic, em Python, é o único que mexe nas tabelas, com qualquer uma das APIs. Ele roda como `migrate`: um init container no Kubernetes, um service que roda uma vez no Compose. Uma trava no
banco faz as execuções simultâneas se revezarem.

Uma migration só acrescenta. O que ela torna inútil é removido numa versão posterior, porque durante um deploy os pods antigos ainda trabalham nas tabelas novas.

## O que custa e o que dá

- **A API nunca muda uma tabela.** No chart e no Compose ela ainda usa o mesmo usuário de banco do `migrate`, que poderia: separar os dois ficou de fora.
- **Quem instala a API em Go também baixa a imagem do Python**, de uns 480 MB, para um passo de poucos segundos.
- **O código em Go precisa saber que versão das tabelas espera.** Um teste compara esse número com as migrations.
- **Voltar atrás dá trabalho.** A versão antiga não conhece as migrations novas, então as tabelas precisam voltar antes.
- **Cada revisão é escrita duas vezes**, já que o MySQL não consegue desfazer a mudança de uma tabela e o PostgreSQL consegue.
