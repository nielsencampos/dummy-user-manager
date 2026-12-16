# 10. A checagem de vazamento falha aberta

[English](0010-the-breach-check-fails-open.md) · **Português (Brasil)** · [Español (Latinoamérica)](0010-the-breach-check-fails-open.es-419.md)

**Aceita**, desde a 3.0.0 · [Todas as decisões](README.pt-BR.md)

## A situação

Uma senha que apareceu num vazamento é a primeira que um atacante tenta. O [Pwned Passwords](https://haveibeenpwned.com/Passwords) conhece centenas de milhões delas, e dá para perguntar sem contar a ele a senha. Mas ele
é de outra pessoa, na internet. E se não responder?

## As opções

- **Recusar a senha nova** (falhar fechada). Ninguém define uma senha fraca, e uma queda deles para os nossos admins, talvez no meio de um incidente.
- **Aceitar, com um aviso** (falhar aberta).
- **Ter uma cópia da lista aqui.** Nenhuma dependência, e muitos gigabytes para guardar e atualizar.

## A decisão

Aceitar, e escrever um aviso no log. A checagem protege de uma escolha ruim, não de um ataque em andamento. Ela tem 3 segundos para cada etapa, e pode ser configurada para recusar (o padrão), só avisar ou não enviar nada.

Uma regra sobre quem pode entrar deve fazer o contrário, e falhar fechada. A diferença é o que se perde em cada caso.

## O que custa e o que dá

- **Uma queda dos outros nunca é uma queda daqui.**
- **Um buraco silencioso, se ninguém lê o log.** Aconteceu: num cluster só com IPv6, a regra de rede do chart não deixava essa chamada sair, e a checagem teria aceitado tudo. Quem achou foi a leitura das regras, e não um alarme. Está corrigido.
- **É a única chamada da API para a internet**, e as regras de rede precisam permiti-la.
