# 1. Duas APIs, um contrato gravado

[English](0001-two-apis-one-recorded-contract.md) · **Português (Brasil)** · [Español (Latinoamérica)](0001-two-apis-one-recorded-contract.es-419.md)

**Aceita**, para a 4.0.0 · [Todas as decisões](README.pt-BR.md)

## A situação

Quem instala o projeto escolhe uma API em Python ou uma em Go. Isso só vale alguma coisa se ninguém conseguir distinguir as duas do lado de fora.
Um arquivo OpenAPI diz quais campos uma rota recebe. Não diz que um nome com um número ganha esta mensagem e não aquela, nem qual erro
aparece primeiro quando há dois.

## As opções

- **Só o arquivo OpenAPI.** Barato, e cada equipe preenche as lacunas do seu jeito. As diferenças aparecem em produção.
- **Gerar as duas a partir de uma descrição.** Geradores de código cuidam de tipos e rotas, e param onde as regras começam.
- **Escrever à mão as respostas esperadas.** Testa o que o autor lembrou, que não é o mesmo que a API faz.
- **Gravar o que a API existente responde**, e exigir o mesmo da outra.

## A decisão

Gravamos. Em [`api/cases/`](../../api/cases) há mais de 1.400 requisições em JSON puro, cada uma com o status, os cabeçalhos e o corpo que a API em Python deu. Os testes do próprio
Python comparam com elas, e os de Go também, nos dois bancos. O que uma resposta não mostra, como travas e logs, está escrito no [contrato](../contract.md) (em inglês).

Quando a página e o código discordam, quem tem razão é o código.

## O que custa e o que dá

- **Toda mudança numa resposta é uma mudança visível**, num arquivo que alguém lê. Uma versão nova de uma biblioteca que muda o texto de um erro também derruba os testes.
- **Achou bugs antes de o Go existir.** Para gravar uma resposta é preciso olhar para ela, e duas estavam erradas.
- **O gravador aceita o que a aplicação disser**, com bug e tudo. A checagem de verdade é uma pessoa lendo o diff.
- **O Go herdou detalhes que ninguém escolheria**, como um cabeçalho `Allow` incompleto. Ser igual ganhou de ser bonito.
- **Duas implementações são o dobro do trabalho, para sempre.** Faz sentido numa vitrine. Fora dela, escolha uma.
