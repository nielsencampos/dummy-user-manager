# 14. Um site que lê os textos onde eles estão

[English](0014-a-site-that-reads-the-texts-where-they-are.md) · **Português (Brasil)** · [Español (Latinoamérica)](0014-a-site-that-reads-the-texts-where-they-are.es-419.md)

**Aceita**, na 4.0.0 · [Todas as decisões](README.pt-BR.md)

## A situação

A documentação se lê bem no GitHub, mas lá não há busca, nem menu, nem como trocar a língua de uma página sem procurar o link. Um site dá tudo isso. E traz um risco que todo projeto conhece: duas cópias do mesmo
texto, e uma delas velha.

## As opções

- **Não ter site.** Nada para manter. O GitHub já mostra os arquivos.
- **Docusaurus.** Completo, e quer cada língua na sua pasta: cópias, ou mudar todos os textos de lugar.
- **Hugo.** Um programa só, sem pacotes, e entende nomes como `xok.pt-BR.md`. O visual ficaria por nossa conta.
- **Starlight.** Feito para documentação, com a busca, o menu, as línguas e o tema escuro prontos. Quer um título escrito de um jeito especial em cada arquivo, uma pasta por língua, e traz uns 300 pacotes do npm.

## A decisão

Starlight, com o visual dele e as nossas cores. O site se adapta aos textos, e nunca o contrário: eles não têm nada que só o site conheça. Um script pequeno, o [`site/prepare.mjs`](../../site/prepare.mjs), monta as páginas
durante o build, a partir dos arquivos do repositório. O git ignora o que ele escreve, então não há segunda cópia para envelhecer.

O CI monta o site a cada mudança, segue cada link como um visitante seguiria e desenha cada diagrama num navegador de verdade. Ele só vai ao ar com uma versão nova: o que está lá nunca descreve algo que ninguém consegue instalar ainda.

## O que custa e o que dá

- **Um texto só, em dois lugares para ler.** Uma página nova em `docs/` aparece no site sozinha.
- **Node e uns 300 pacotes**, num projeto que não tinha nada disso. Eles têm versão travada, só servem para montar o site, e nenhum chega a uma imagem. Ainda assim, cada um é código de outra pessoa rodando no nosso CI.
- **O script é nosso.** Quando o Starlight mudar o jeito de ler uma página, quem conserta somos nós.
- **Um erro de digitação corrigido hoje só vai ao ar com a próxima versão**, e no GitHub na mesma hora.
