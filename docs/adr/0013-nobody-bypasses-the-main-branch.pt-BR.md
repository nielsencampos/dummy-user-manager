# 13. Ninguém passa por cima da branch main

[English](0013-nobody-bypasses-the-main-branch.md) · **Português (Brasil)** · [Español (Latinoamérica)](0013-nobody-bypasses-the-main-branch.es-419.md)

**Aceita**, na 4.0.0 · [Todas as decisões](README.pt-BR.md)

## A situação

Uma mudança só entra na `main` por pull request, e só com todas as checagens verdes. Até a 3.0.0, essa regra tinha uma exceção: um admin do repositório podia passar por cima. O motivo era bom. Com uma pessoa só no comando, uma regra
que dá errado poderia trancar do lado de fora a única que sabe consertar.

Mas uma exceção para o dono é uma exceção para quem tem mais pressa. E este projeto diz que ninguém faz merge no vermelho.

## As opções

- **Manter a exceção**, e prometer não usar.
- **Pedir a aprovação de uma segunda pessoa.** Melhor do que qualquer checagem, e impossível com um mantenedor só: ninguém aprova o próprio pull request.
- **Nenhuma exceção**, e a mesma regra para todos.

## A decisão

Nenhuma exceção. O histórico ajudou: as últimas 40 mudanças na `main` tinham passado pela regra, e nenhuma usou a exceção. Ela não protegia ninguém, e só dizia que a regra não era séria.

As aprovações exigidas continuam em zero, porque não há outra pessoa a quem pedir. O que precisa estar verde é o `ci-ok`, que espera todas as outras checagens.

## O que custa e o que dá

- **Uma correção urgente também espera o CI**, uns 7 minutos. Se quem quebrou foi o próprio CI, a primeira coisa a consertar é ele.
- **Ainda há uma saída, e ela faz barulho.** O dono pode desligar a regra inteira nas configurações do GitHub. É um passo que alguém dá de propósito, e precisa desfazer, e não um botão ao lado do merge.
- **Protege da pressa, e não do dono.** Quem pode mudar as configurações pode mudar esta. O que protege de uma conta roubada é o login do GitHub.
- **A regra está em código**, no [`infra/github/main.tf`](../../infra/github/main.tf), então devolver a exceção é uma mudança que todos veem.
