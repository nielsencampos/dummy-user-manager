# XGH, CI/CD e XOK

[English](xok.md) · **Português (Brasil)** · [Español (Latinoamérica)](xok.es-419.md)

<p align="center">
  <img src="../assets/xok.svg" alt="Selo XOK: um raio acerta um pato de borracha amarelo, que não tira a gravata, dentro de um selo escrito eXtreme OverKill engineering" width="260">
</p>

Uma API para gerenciar 26 usuários inventados, com duas linguagens, dois bancos, um chart de Kubernetes e mais de 1.400 respostas gravadas. Por quê?

Porque este projeto é uma vitrine de dois extremos: o descuido e o exagero. Vendo os dois, fica mais fácil achar o ponto certo para o seu trabalho, que raramente é aqui.

- [Os três, em palavras simples](#os-três-em-palavras-simples) · [A mesma mudança, de três jeitos](#a-mesma-mudança-de-três-jeitos)
- [O que basta para a maioria dos projetos](#o-que-basta-para-a-maioria-dos-projetos) · [O que cada exagero achou](#o-que-cada-exagero-achou) · [Quanto custa ser robusto](#quanto-custa-ser-robusto)
- [Como este projeto foi feito](#como-este-projeto-foi-feito) · [Histórias](#histórias) · [O manifesto](#o-manifesto)

## Os três, em palavras simples

### XGH

XGH quer dizer *eXtreme Go Horse*. É uma piada brasileira: um método de trabalho de mentira, com a sua própria lista de regras, que ri de quem programa com pressa e sem cuidado. As ideias dele, nas nossas palavras: a primeira solução que vem à cabeça é
a certa. Um bug só existe quando alguém o vê. Se compilou, está pronto. Cada conserto traz problemas novos, e esses ficam para depois.

A gente ri porque todo mundo já fez. Ninguém planeja fazer. É quinta-feira, o cliente está esperando, e o comentário `TODO: arrumar isto` leva a culpa embora.

O [texto original](https://gohorse.com.br/extreme-go-horse-xgh.html) tem 22 regras. A linguagem é grosseira, com ofensas que não repetimos nem apoiamos.

### CI/CD

Este é sério. Quando várias pessoas mexem no mesmo código, ou uma pessoa mexe em vários dias, alguém precisa conferir se as partes ainda funcionam juntas. CI/CD é entregar isso a uma máquina.

- **CI, integração contínua:** cada mudança, por menor que seja, vai para um lugar compartilhado, e uma máquina monta tudo e roda os testes. Se algo quebrou, você descobre em minutos, enquanto ainda lembra do que fez.
- **CD tem dois sentidos**, e muita gente confunde:
  - **Entrega contínua** (*delivery*): depois dos testes, a versão fica pronta para ser instalada. Uma pessoa decide quando.
  - **Implantação contínua** (*deployment*): não há pessoa. O que passa nos testes vai para produção sozinho.

Para quem escreve código, significa que "na minha máquina funciona" deixa de ser argumento, e que lançar uma versão deixa de ser um evento. O GitHub tem [uma boa introdução](https://github.com/resources/articles/ci-cd), em inglês.

**Este projeto faz entrega contínua.** De um push até algo que dá para instalar:

1. Você faz o push, e tudo abaixo começa sozinho, quase tudo ao mesmo tempo.
2. O código é conferido sem rodar: formato, tipos, erros comuns, ortografia, vulnerabilidades conhecidas.
3. Os testes rodam num PostgreSQL de verdade e num MySQL de verdade, para as duas APIs.
4. Um robô usa a API como uma pessoa usaria, no navegador também, em cada combinação.
5. As três imagens são montadas e testadas. O chart Helm é gerado com cada escolha. A documentação é conferida em três línguas, e o site dela é montado.
6. Uma última checagem só fica verde se todas as outras ficaram. Leva uns 7 minutos. Aí uma pessoa decide fazer o merge.
7. Na `main`, as imagens são publicadas com o número do commit. Quando uma pessoa cria uma tag, como `v4.0.0`, são publicadas com essa versão, o chart logo depois, e o site por último.

E para aí. Nada é instalado sozinho em lugar nenhum: não há um servidor nosso esperando por isso.

### XOK

XOK quer dizer *eXtreme OverKill engineering*, a engenharia do exagero extremo. Você não vai achar em livro nenhum, porque nós o inventamos, aqui, como resposta ao XGH. Se um faz de menos, o outro faz demais: tudo que as boas práticas recomendam, de uma
vez só, para um problema que não pediu nada disso.

É uma piada que funciona. Tudo neste repositório roda, é testado e foi escolhido por um motivo. A piada é o tamanho do problema.

## A mesma mudança, de três jeitos

A tarefa: **acrescentar um telefone ao usuário.**

**XGH.** São 17h40 de uma sexta-feira. Você abre o banco de produção e cria a coluna na mão. Muda o código direto no servidor, que é mais rápido. Funciona de primeira, com o seu próprio telefone. O commit diz `agora vai`, e o
seguinte, às 18h15, diz `agora foi`. Na segunda, alguém pergunta por que ninguém sem telefone consegue entrar.

**Com CI/CD.** Você cria uma branch. A coluna vai numa migration, e é opcional. Você escreve um teste para um usuário com telefone e um para um sem. A máquina roda tudo, um colega lê, você aperta um botão. Na
terça está em produção, e a única novidade é que não há novidade.

**XOK.** Você respira fundo, e então:

1. Uma migration, escrita duas vezes, para dois bancos, com o caminho de volta, e que possa rodar de novo se parar no meio.
2. O comentário da coluna nova no banco, e a linha dela no dicionário de dados, em três línguas, porque um teste compara os dois.
3. A API em Python, e depois a de Go, com a mesma mensagem para um número errado, até a vírgula.
4. O contrato exportado de novo, novas requisições gravadas para cada jeito de errar, e alguém lendo o diff.
5. A ferramenta que copia um banco para o outro, que ainda não conhece a coluna, e cujo teste já falhou.
6. A ferramenta do assistente de IA, com a pergunta que uma pessoa precisa responder antes de um telefone mudar.
7. Quatro combinações, com e sem TLS, nas imagens finais.

O telefone continua opcional. O pato aprova.

Ou, em música:

- **XGH é punk.** Três acordes, volume no talo, e commit.
- **CI/CD é o single bem gravado.** Ensaiado, no tempo, três minutos, e toca no rádio.
- **XOK é rock progressivo.** Vinte minutos, uma mudança de ritmo que ninguém pediu e um solo de flauta porque dava. Quem gosta acha cada segundo necessário.

Este projeto podia ser uma música de três minutos sobre usuários. Virou um álbum conceitual duplo, com duas APIs, dois bancos e um pato de gravata na capa. Os três são boa música. A arte é saber qual deles o momento pede.

## O que basta para a maioria dos projetos

Esta é a parte para levar para casa. Três coisas, e cabem numa tarde:

1. **Trave as versões**, e nada muda sozinho.
2. **Um teste que passe pelo caminho principal**, a cada mudança. Entrar, fazer aquilo pelo qual as pessoas pagam, ver o resultado.
3. **Ninguém faz merge no vermelho, nem o dono.** A mais difícil das três, porque a pressa é sempre do dono.

Com elas, atualizar um pacote volta a ser o que deveria: chato. Depois, assunto por assunto:

| | XGH, e o que custa depois | O que este projeto faz | **O que basta para a maioria** |
|---|---|---|---|
| **Testes** | "Eu testei." Uma vez, ontem, outra versão | Milhares, em dois bancos, e testes que testam os testes | O caminho principal, e um para cada bug que você consertou |
| **Segredos** | A senha no código, "só por enquanto". Fica no histórico para sempre | Hashes, chaves geradas, e uma busca por cada segredo nos logs | Variáveis de ambiente, `.env` fora do git, e o alerta de segredo vazado da sua plataforma |
| **Mudar tabelas** | À mão, em produção, de cabeça | Migrations para dois bancos, que só acrescentam, com trava e tempo limite | Qualquer ferramenta de migration, rodada antes de a versão nova subir |
| **O banco** | O do tutorial | Dois, com o mesmo comportamento, e uma ferramenta para mudar de um para o outro | Um. Sem preferência, PostgreSQL. Aprenda bem esse |
| **Regras de rede** | Tudo aberto, até o dia em que importa | Uma política por pod, testada por dentro em 8 combinações | O banco fora da internet. Só isso já resolve quase tudo |
| **Versões** | `latest`, e uma surpresa na segunda | Digests, e testes que comparam os lugares onde estão escritos | Um lockfile no repositório, e um robô que propõe atualizações |
| **Documentação** | "O código é a documentação", diz quem o escreveu | Três línguas, com checagem de links, gramática e estrutura | Um README que leve alguém do zero até rodar, testado por outra pessoa |
| **Deploy na sexta** | Às 18h, com o telefone desligado | Nunca, e está no [manifesto](#o-manifesto) | Não, se voltar é difícil. Se voltar é fácil e testado, é um dia como outro |

Às vezes o ponto certo fica mais perto do XGH do que de nós. Um script que você vai usar uma vez não precisa de teste. Um protótipo para descobrir se alguém quer a coisa pode ser feio, desde que **seja jogado fora depois**, que é a parte que nunca acontece.

## O que cada exagero achou

Exagero custa tempo. Às vezes devolve um pouco. Este é o nosso placar, com o que cada um achou aqui, e quando você não precisa dele:

| O exagero | O que custa | O que achou | Você não precisa quando |
|---|---|---|---|
| **Gravar toda resposta da API** | Mudar uma mensagem é mudar um arquivo, e alguém o lê | Dois bugs que já estavam na 3.0.0. Algumas pessoas não conseguiam entrar com o e-mail do jeito que o cadastraram, e uma senha podia terminar numa quebra de linha invisível | Só o seu site chama a sua API |
| **Tirar cada trava para ver o teste falhar** | Muitas execuções, uma para cada trava e banco | Testes que passavam pelo motivo errado: as travas do próprio MySQL escondiam a que faltava | Duas requisições nunca mudam o mesmo dado ao mesmo tempo |
| **Pedir para uma pessoa clicar** | Meia hora de alguém | Com centenas de testes passando, uma pergunta cortada ao meio e uma caixinha que confundia quem devia responder | Nunca. Este, faça sempre |
| **Uma segunda revisão antes de cada merge, de quem não escreveu** | Esperar | Uma data que mudava quando não devia, e um limite que faltava: cinco requisições podiam derrubar uma cópia da API | Dá para pular a cerimônia, não o segundo par de olhos |
| **Reler as regras de rede** | Uma piada ruim | Veja abaixo | O banco está fora da internet, e isso basta para você |

Sobre esse último. Alguém fez uma piada com `0.0.0.0/0`, o endereço que significa "todo mundo", e o gêmeo dele no IPv6. Para ver se a piada estava certa, fomos ler as nossas próprias regras, e faltava o gêmeo. Num cluster só com IPv6, a checagem de senhas
vazadas nunca teria conseguido sair, e teria aceitado qualquer senha, com só uma linha no log para contar. Um trocadilho achou um buraco que nenhum teste tinha achado.

A lição do placar: **nenhum tipo de teste basta sozinho.** Cada um tem um ponto cego. E alguém precisa testar os testes.

## Quanto custa ser robusto

Aqui, mudar o número de uma versão encontra um contrato, um teste e o [Severino, o porteiro](#o-porteiro). Não ficou mais difícil mudar as coisas. Uma API inteira em Go, um segundo banco e três imagens entraram sem ninguém cruzar os dedos na hora do merge. Ficou mais difícil **errar**.

Mas tem um preço. Cada mudança demora mais. Há mais coisa para manter: para cada duas linhas de programa, umas três de teste. E o atalho que resolveria numa tarde não passa.

Para um banco ou uma operadora de telefonia, é barato. Para uma lista de compras, seria loucura. Robustez não é de graça, então a pergunta nunca é "é uma boa prática?". É **quanto disso este projeto precisa?** Este aqui levou tudo, de propósito, para mostrar como é.

Ele também sabe onde parar. Não há microsserviços, frontend, ORM nem envio de e-mail. A versão 5.0 já tem até codinome, *XOKzão*: os 26 usuários divididos em 5 serviços que conversam por uma fila. Não vai acontecer.
Saber o que recusar é metade da lição.

## Como este projeto foi feito

Existem jeitos de organizar o trabalho, e eles têm nome. Em resumo, e cada um com um lugar para ler mais:

**Waterfall, ou cascata.** O trabalho desce em degraus, e cada um termina antes do seguinte: entender, desenhar, construir, testar, entregar. O plano é aprovado no começo, e mudá-lo depois sai caro, então há muito cuidado antes da primeira linha. Serve quando desfazer é impossível ou caríssimo,
como numa ponte. Dói quando só no fim você descobre que construiu a coisa errada. [Mais](https://pt.wikipedia.org/wiki/Modelo_em_cascata).

**Ágil.** Não é um método, é um conjunto de valores, escrito em 2001: pessoas acima de processos, software funcionando acima de documentos, trabalhar com o cliente acima de discutir o contrato, e responder à mudança acima de seguir o plano. Na prática: entregar uma parte pequena, mostrar, aprender, escolher a próxima.
Serve quando ninguém ainda sabe a resposta inteira. Dói quando vira desculpa para não ter plano. [O manifesto](https://agilemanifesto.org/iso/ptbr/manifesto.html).

**Scrum.** Um jeito de ser ágil, com ritmo. O trabalho anda em *sprints*, ciclos de um mês ou menos, cada um com um objetivo. Há três papéis: quem decide o que vale mais (o Product Owner), quem constrói (os Developers) e quem cuida do processo (o Scrum Master). Uma lista de tudo que se quer, um pedaço dela para esta
sprint, uma reunião curta por dia e, no fim, uma para mostrar o resultado e outra para melhorar. Ideia nova espera a próxima sprint. Serve para um time com um produto. Dói quando só sobram as reuniões. [O guia](https://scrumguides.org/docs/scrumguide/v2020/2020-Scrum-Guide-PortugueseBR-3.0.pdf).

**Kanban.** O trabalho fica num quadro, em colunas como "a fazer", "fazendo" e "feito", e a regra principal é um **limite para quanto se faz ao mesmo tempo**. Nada novo começa antes de algo terminar. Não há sprints, e o plano pode mudar qualquer dia, desde que o que começou seja terminado. Serve para trabalho que chega o
tempo todo, como suporte. Dói sem o limite, quando é só uma parede cheia de cartões. [O guia](https://kanbanguides.org/the-kanban-guide/2020.12/pdf/kanban-guide.v2020.12.pt-BR.pdf).

### E aqui?

A versão 4.0 não foi nenhum deles, e foi um pouco de cada.

**Por fora, cascata.** Havia um plano escrito antes do código, com fases numa ordem que não dava para trocar: primeiro congelar o que a API responde, depois o segundo banco, depois a segunda linguagem, depois as imagens, e este texto perto do fim. Cada fase congelava algo que a seguinte copiava. Copiar o que ainda se
mexe é copiar duas vezes.

**Por dentro, ágil.** Cada fase foi uma entrega pequena: construída, testada, revisada e com o seu próprio merge. E o plano mudou no caminho, bastante. A fase que gravou as respostas achou dois bugs, então nasceu uma fase "0b" para consertá-los antes de o Go copiá-los. Os comentários no banco foram uma ideia do meio do caminho.
O servidor MCP como serviço também. O que se decidiu, e por quê, foi escrito no plano na hora.

**No meio, um quadro.** Uma tabela com uma linha por fase, do que ela dependia, e uma caixinha para marcar. Uma fase só começava quando as de que precisava estavam prontas, e algumas andaram ao mesmo tempo, quando quase não encostavam uma na outra.

**Nada de Scrum.** Sem sprints, sem papéis, sem reunião diária. Com uma pessoa decidindo, e um assistente de IA que escreveu boa parte do código em sessões separadas, uma reunião diária seria uma pessoa conversando com um pato. O que, para ser justo, também aconteceu.

**O que custou.** Tudo sai numa versão só, no fim. Então os consertos da primeira fase esperaram a última para chegar a quem usa o projeto. A atualização é maior, e precisou ser testada inteira. E por um tempo o que estava na `main` não era o que se podia instalar. Com gente esperando, versões menores teriam sido a
escolha certa.

## Histórias

### De onde vêm o "dummy" e o pato

Os usuários são inventados: *dummy data*, dados de mentira. O nome também acena para aqueles velhos livros amarelos que explicavam coisas difíceis em palavras simples, sem vergonha nenhuma de ainda não saber. Este projeto tenta fazer o mesmo com Kubernetes, travas e contratos.

E o pato é de borracha, aquele para quem os programadores explicam o código, linha por linha, até acharem o bug sozinhos. Este usa gravata porque também participa das reuniões de arquitetura. Ele ganhou quatro versões do selo antes de existir uma única linha de Go.

### O porteiro

O Dependabot é um robô que propõe atualizações. Numa semana ele veio com duas, com o mesmo botão verde. Na porta estava o Severino, que é como chamamos os testes que comparam versões. Ele olha a cara, olha o crachá, e só depois abre:

> — Boa tarde, vim atualizar o uv.<br>
> — Só na imagem? E no CI?<br>
> — Bom... volto outro dia.<br>
> — E esse MySQL 26.7 aí com você?<br>
> — É só uma atualizaçãozinha de pacote...<br>
> — Esse nem entra. Aqui é só LTS, com crachá.

É, Dependabot, não é mais assim não.

A primeira mudava uma versão num dos dois lugares onde ela está escrita, e um teste exige que os dois sejam iguais. A segunda parecia igual, e não era: o MySQL agora conta as versões por ano e mês, e a 26.7 não é uma das que têm suporte longo (LTS). Ela levaria o banco para outra linha, com o nome de "atualização de
pacote". Famosas últimas palavras, ao lado de "é rapidinho" e "nem precisa testar, mudei uma linha só".

O que ensina, sem piada: um robô que atualiza é boa companhia para um teste que diz não. Um sem o outro é metade do trabalho.

### O teste que não rodou

O Go é esperto: se nada mudou desde a última vez, ele mostra o resultado antigo em vez de rodar o teste de novo. Mas as nossas respostas gravadas ficam fora da pasta do Go, então ele não vê quando elas mudam. Quebramos uma resposta de propósito, e os testes disseram: passou.

Na tela, ao lado, havia uma palavrinha: `(cached)`. Ela já estava lá em duas revisões anteriores, e ninguém tinha lido. Na máquina do CI os testes rodaram de verdade em cada execução, como os logs mostram, então nada errado passou. O conserto foi uma opção, `-count=1`.

Um teste que mente é pior do que nenhum. "Passou" não basta: veja se rodou. E o ritual mais antigo da profissão, fechar tudo, limpar o cache e rodar de novo, só para garantir, desta vez era a resposta certa.

### Fé, com caminho de volta

Um script muda a instalação inteira de um banco para o outro. Para confiar nele, nós o fizemos falhar de propósito: em cada passo, antes, depois, e com alguém apertando Ctrl-C no meio. 38 vezes. Depois, mais 20, cada uma interrompida num momento diferente. Em todas, o sistema voltou sozinho no banco antigo. Lá pela vigésima dessa última rodada, ficou claro que o trabalho pedia um pouco de XGH no
sangue, ou fé. Daí veio uma das regras abaixo.

## O manifesto

Com a devida solenidade, as regras do eXtreme OverKill engineering:

1. **"Requisitar-me-á Vossa Senhoria, em era vindoura, aquilo que esta etapa já ora resolve."**<br>
   *Provérbio em português arcaico.* No de hoje: um dia você pediria isso, então já fiz.
2. **Todo exagero é desnecessário, até achar o primeiro bug.**
3. **Pode crescer à vontade, desde que o teste cresça junto.**<br>
   É grande? É. Mas cada pedaço tem um teste, um motivo e alguém que tentou derrubar.
4. **Tenha milhares de testes automáticos, e ainda assim peça para alguém clicar.**
5. **Tire a tranca da porta e veja se o alarme toca.** Um teste que nunca falhou ainda não provou nada.
6. **`latest` não é versão. É estado de espírito.**
7. **XGH é ter fé. XOK é ter fé e um script que volta sozinho.**
8. **Todo "tem certeza?" foi escrito por alguém a quem ninguém perguntou.**<br>
   O nosso script que troca de banco pergunta uma vez, e nunca apaga o antigo: só diz onde ele está.
9. **Em caso de emergência, quebre o vidro. Atrás dele tem um bilhete: conserte o CI.**

E a regra de ouro:

> **Deploy na sexta à noite, nem com 1.400 testes verdes. O pato também tem fim de semana.** 🦆

*Leve os padrões, deixe o exagero.* Se quer ver como tudo funciona, vá para a [arquitetura](architecture.pt-BR.md). Se quer saber por quê, vá para as [decisões](adr/README.pt-BR.md). E se você acabou de chegar, o [mapa](tree.pt-BR.md) mostra onde está cada coisa.
