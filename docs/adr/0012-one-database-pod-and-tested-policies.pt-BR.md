# 12. Um pod de banco, e políticas testadas

[English](0012-one-database-pod-and-tested-policies.md) · **Português (Brasil)** · [Español (Latinoamérica)](0012-one-database-pod-and-tested-policies.es-419.md)

**Aceita**, na 3.0.0 para o PostgreSQL, para os dois bancos na 4.0.0 · [Todas as decisões](README.pt-BR.md)

## A situação

O chart Helm precisa servir para quem quer experimentar em cinco minutos e para quem já tem um banco gerenciado. E ele cria políticas de rede, que têm uma armadilha: num cluster cuja rede não as aplica, elas são aceitas, não bloqueiam nada, e ninguém fica sabendo.

## As opções

Para o banco: um chart pronto de outra pessoa, um **operator** (um programa que cuida do banco por você, com réplicas e backups), ou um StatefulSet pequeno nosso, com a imagem oficial.

Para as políticas: confiar no YAML, ou tentar.

## A decisão

Um StatefulSet nosso, com um pod e um volume, para experimentar. Para algo sério, `database.mode=external` recebe o endereço de um banco gerenciado, ou de um que um operator como o CloudNativePG cuide. O chart diz isso em vez de fingir.

As políticas são tentadas. Um script cria um cluster, instala cada uma das 8 combinações e, de dentro dos pods, tenta o que deveria funcionar e o que deveria falhar. Depois apaga as políticas e confere que o bloqueado agora passa. Sem essa última parte, uma rede quebrada também pareceria segura.

## O que custa e o que dá

- **Nenhum chart alheio muda debaixo dos nossos pés**, e o banco roda com as mesmas restrições da API: sem root, e com o sistema de arquivos só para leitura.
- **Nenhuma réplica, nenhum failover, nenhum backup** no cluster. Se esse pod para, a API para.
- **A checagem leva uns 17 minutos** e precisa da internet, então não roda a cada mudança: só à mão, antes de uma release e depois de mexer na rede.
- **Foi provada no kind**, um cluster dentro do Docker. Outro plugin de rede pode se comportar de outro jeito, então o [guia do EKS](../eks-rds.pt-BR.md#5-prove-que-as-políticas-funcionam) tem um comando para provar lá.
