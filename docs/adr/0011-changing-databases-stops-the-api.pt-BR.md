# 11. Trocar de banco exige parar a API

[English](0011-changing-databases-stops-the-api.md) · **Português (Brasil)** · [Español (Latinoamérica)](0011-changing-databases-stops-the-api.es-419.md)

**Aceita**, para a 4.0.0 · [Todas as decisões](README.pt-BR.md)

## A situação

Quem pode escolher um banco também pode querer trocá-lo depois, do PostgreSQL para o MySQL ou de volta, com os usuários, as sessões e os tokens.

## As opções

- **Escrever nos dois por um tempo**, e depois desligar o antigo. Ninguém nota a troca. Também é o caminho mais difícil: cada escrita pode funcionar num e falhar no outro, e alguém precisa achar e consertar as diferenças.
- **Uma ferramenta de replicação**, que acompanha as mudanças de um e as repete no outro. Certa para uma base grande, e mais um sistema para aprender e rodar por uma noite.
- **Parar, copiar, subir.**

## A decisão

Parar. O `migrate-db` lê o banco antigo como ele estava num instante, escreve tudo numa transação, lê de volta e compara cada linha, e só então confirma. Ele só escreve num banco vazio: linhas nunca são misturadas. O antigo só é
lido, e continua lá.

Em volta disso, um script faz a mudança inteira no Compose, e o chart a faz num cluster, recusando cada passo dado cedo demais.

## O que custa e o que dá

- **Nunca há dúvida sobre qual deles está certo**, e voltar é fácil até alguém escrever no novo.
- **A API fica fora do ar:** cerca de um minuto num cluster com poucos usuários. A cópia de 100.000 usuários levou menos de 40 segundos numa máquina.
- **O tempo cresce com os dados.** Para milhões de usuários, ou para quem não pode parar, é a ferramenta errada.
- **A cópia precisa conhecer as tabelas novas.** Um teste falha quando uma migration acrescenta uma coluna que ela não copia.
