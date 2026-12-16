# 1. Two APIs, one recorded contract

**English** · [Português (Brasil)](0001-two-apis-one-recorded-contract.pt-BR.md) · [Español (Latinoamérica)](0001-two-apis-one-recorded-contract.es-419.md)

**Accepted**, for 4.0.0 · [All decisions](README.md)

## The situation

Whoever installs the project picks an API in Python or one in Go. That is only worth something if nobody can tell them apart from outside.
An OpenAPI file says which fields a route takes. It does not say that a name with a digit gets this message and not that one, nor which error
comes first when there are two.

## The options

- **Only the OpenAPI file.** Cheap, and each team fills in the gaps in its own way. The differences show up in production.
- **Generate both from one description.** Code generators cover types and routes, and stop where the rules start.
- **Write the expected answers by hand.** It tests what the author remembered, which is not the same as what the API does.
- **Record what the existing API answers**, and demand the same from the other.

## The decision

We record. [`api/cases/`](../../api/cases) has more than 1,400 requests in plain JSON, each with the status, the headers and the body that the Python API gave. Python's own
tests compare against them, and so do Go's, on both databases. What an answer does not show, such as locks and logs, is written in the [contract](../contract.md).

When the page and the code disagree, the code is right.

## What it costs, and what it gives

- **Every change of an answer is a visible change**, in a file that somebody reads. A new version of a library that rewords an error also fails the tests.
- **It found bugs before Go existed.** To record an answer you have to look at it, and two were wrong.
- **The recorder takes whatever the app says**, bugs included. The real check is a person reading the diff.
- **Go inherited details that nobody would choose**, such as an incomplete `Allow` header. Being equal won over being pretty.
- **Two implementations are twice the work, forever.** It makes sense in a showcase. Elsewhere, pick one.
