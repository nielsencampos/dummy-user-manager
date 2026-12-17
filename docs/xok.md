# XGH, CI/CD and XOK

**English** · [Português (Brasil)](xok.pt-BR.md) · [Español (Latinoamérica)](xok.es-419.md)

<p align="center">
  <img src="../assets/xok.svg" alt="XOK badge: lightning strikes a yellow rubber duck, who keeps his tie on, inside a seal that says eXtreme OverKill engineering" width="260">
</p>

A user management API for 26 made-up users, with two languages, two databases, a Kubernetes chart and more than 1,400 recorded answers. Why?

Because this project is a showcase of two ends: carelessness and excess. Seeing both, it is easier to find the right point for your own work, which is almost never here.

- [The three, in plain words](#the-three-in-plain-words) · [The same change, three ways](#the-same-change-three-ways)
- [What is enough for most projects](#what-is-enough-for-most-projects) · [What each excess found](#what-each-excess-found) · [What robust costs](#what-robust-costs)
- [How this project was made](#how-this-project-was-made) · [Stories](#stories) · [The manifesto](#the-manifesto)

## The three, in plain words

### XGH

XGH stands for *eXtreme Go Horse*. It is a Brazilian joke: a fake work method, with its own list of rules, which makes fun of programming in a hurry and without care. Its ideas, in our words: the first solution you think of is
the right one. A bug only exists once somebody sees it. If it compiles, it is ready. Each fix brings new problems, and those are for later.

People laugh because everybody has done it. Nobody plans to. It is Thursday, the client is waiting, and the comment `TODO: fix this` makes the guilt go away.

The [original text](https://gohorse.com.br/extreme-go-horse-xgh.html) has 22 rules. It is in Portuguese only, and its language is rude, with insults that we do not repeat nor share.

### CI/CD

This one is serious. When several people change the same code, or one person does on several days, somebody has to check that the parts still work together. CI/CD hands that to a machine.

- **CI, continuous integration:** every change, however small, goes to a shared place, and a machine builds it and runs the tests. If something broke, you know in minutes, while you still remember what you did.
- **CD has two meanings**, and people mix them up:
  - **Continuous delivery:** after the tests, the version is ready to be installed. A person decides when.
  - **Continuous deployment:** there is no person. Whatever passes the tests goes to production by itself.

For whoever writes code, it means that "it works on my machine" is no longer an argument, and that releasing stops being an event. GitHub has [a good introduction](https://github.com/resources/articles/ci-cd).

**This project does continuous delivery.** From a push to something you can install:

1. You push, and everything below starts by itself, most of it at the same time.
2. The code is checked without running it: format, types, common mistakes, spelling, known vulnerabilities.
3. The tests run on a real PostgreSQL and a real MySQL, for both APIs.
4. A robot uses the API as a person would, in a browser too, on each combination.
5. The three images are built and tried. The Helm chart is rendered with every choice. The docs are checked in three languages, and their site is built.
6. One last check is green only if all the others are. It takes about 7 minutes. Then a person decides to merge.
7. In `main`, the images are published with the number of the commit. When a person creates a tag such as `v4.0.0`, they are published with that version, the chart after them, and the site last.

And there it stops. Nothing is installed anywhere by itself: there is no server of ours waiting for it.

### XOK

XOK stands for *eXtreme OverKill engineering*. You will not find it in any book, because we made it up, here, as the answer to XGH. If one does too little, the other does too much: everything that good practice recommends, all at
once, for a problem that did not ask for it.

It is a joke that works. Everything in this repository runs, is tested, and was chosen for a reason. The joke is the size of the problem.

## The same change, three ways

The task: **add a phone number to the user.**

**XGH.** It is 5:40 p.m. on a Friday. You open the production database and add the column by hand. You change the code on the server, since it is faster. It works on the first try, with your own phone number. The commit says `now it works`, and the next
one, at 6:15, says `now it does`. On Monday somebody asks why nobody without a phone number can log in.

**With CI/CD.** You create a branch. The column goes in a migration, and is optional. You write a test for a user with a phone number and one for a user without. The machine runs everything, a colleague reads it, you press a button. It is in production on
Tuesday, and the only news is that there is no news.

**XOK.** You take a deep breath, and then:

1. A migration, written twice, for two databases, with the way back, and safe to run again if it stops halfway.
2. The comment of the new column in the database, and its row in the data dictionary, in three languages, because a test compares them.
3. The Python API, and then the Go one, with the same message for a wrong number, down to the comma.
4. The contract exported again, new recorded requests for each way of getting it wrong, and somebody reading the diff.
5. The tool that copies one database to the other, which does not know the column yet, and whose test already failed.
6. The assistant's tool, with the question that a person has to answer before a phone number changes.
7. Four combinations, with and without TLS, on the final images.

The phone number is still optional. The duck approves.

Or, as music:

- **XGH is punk.** Three chords, the volume at the top, and commit.
- **CI/CD is the well-recorded single.** Rehearsed, in time, three minutes long, and it works on the radio.
- **XOK is progressive rock.** Twenty minutes, a change of rhythm that nobody asked for, and a flute solo because it was possible. Whoever likes it finds every second necessary.

This project could have been a three-minute song about users. It became a double concept album, with two APIs, two databases, and a duck in a tie on the cover. All three are good music. The art is in knowing which one the moment asks for.

## What is enough for most projects

This is the part to take home. Three things, and they fit in one afternoon:

1. **Lock the versions**, so that nothing changes by itself.
2. **One test that goes through the main path**, on every change. Log in, do the thing that people pay for, see the result.
3. **Nobody merges on red, the owner included.** The hardest of the three, because the hurry is always the owner's.

With these, updating a package becomes what it should be: boring. Then, subject by subject:

| | XGH, and what it costs later | What this project does | **Enough for most** |
|---|---|---|---|
| **Tests** | "I tested it." Once, yesterday, another version | Thousands, on two databases, and tests that test the tests | The main path, and one for each bug that you fixed |
| **Secrets** | The password in the code, "only for now". It stays in the history forever | Hashes, generated keys, and a search in the logs for each secret | Environment variables, `.env` out of git, and your platform's alert for leaked secrets |
| **Changing tables** | By hand, in production, from memory | Migrations for two databases, that only add, with a lock and a time limit | Any migration tool, run before the new version starts |
| **The database** | The one in the tutorial | Two, with the same behavior, and a tool to move between them | One. With no preference, PostgreSQL. Learn it well |
| **Network rules** | Everything open, until the day it matters | A policy for each pod, tried from the inside in 8 combinations | The database out of the internet. That alone is most of it |
| **Versions** | `latest`, and a surprise on a Monday | Digests, and tests that compare where they are written | A lock file, committed, and a robot that proposes updates |
| **Documentation** | "The code is the documentation", says whoever wrote it | Three languages, with checks of links, grammar and structure | A README that takes somebody from zero to running, tried by somebody else |
| **Deploy on a Friday** | At 6 p.m., with the phone off | Never, and it is in the [manifesto](#the-manifesto) | Not if going back is hard. If going back is easy and tested, it is a day like any other |

Sometimes the right point is closer to XGH than to us. A script that you will use once needs no test. A prototype to find out whether anybody wants the thing can be ugly, as long as **it is thrown away later**, which is the part that never happens.

## What each excess found

Excess costs time. Sometimes it pays some back. This is our scoreboard, with what each thing found here, and when you do not need it:

| The excess | What it costs | What it found | You do not need it when |
|---|---|---|---|
| **Recording every answer of the API** | Each change of a message is a change in a file, and somebody reads it | Two bugs that were already in 3.0.0. Some people could not log in with their email as they had registered it, and a password could end in an invisible line break | Only your own site calls your API |
| **Removing each lock to see the test fail** | Many runs, one for each lock and database | Tests that passed for the wrong reason: MySQL's own locks hid the one that was missing | Two requests never change the same thing at once |
| **Asking a person to click** | Half an hour of somebody | With hundreds of tests passing, a question cut in half and a box that confused who had to answer | Never. Always do this one |
| **A second review before each merge, by somebody who did not write it** | Waiting | A date that changed when it should not, and a limit that was missing: five requests could stop a copy of the API | You can skip the ceremony, not the second pair of eyes |
| **Reading the network rules again** | One bad joke | See below | The database is out of the internet, and that is enough for you |

About that last one. Somebody made a joke about `0.0.0.0/0`, the address that means "everybody", and its twin in IPv6. To see whether the joke was right, we read our own rules, and the twin was missing. In a cluster with only IPv6, the check for leaked
passwords would never have got out, and it would have accepted every password, with only a line in the log to say so. A pun found a hole that no test had.

The lesson of the scoreboard: **no kind of test is enough alone.** Each has a place where it cannot see. And somebody has to test the tests.

## What robust costs

Here, changing one version number meets a contract, a test and [Jethro, the doorman](#the-doorman). It did not get harder to change things. A whole API in Go, a second database and three images came in with nobody crossing their fingers at a merge. It got harder to make a **mistake**.

But it has a price. Each change takes longer. There is more to keep: for every two lines of program, there are about three of tests. And the shortcut that would do in an afternoon does not pass.

For a bank or a telephone company, that is cheap. For a shopping list, it would be madness. Robustness is not free, so the question is never "is it good practice?". It is **how much of it does this project need?** This one took all of it, on purpose, to show what it looks like.

It also knows where to stop. There are no microservices, no frontend, no ORM, and no email. Version 5.0 already has a codename, *XOKzão* ("big XOK", in Portuguese): the 26 users split into 5 services that talk through a queue. It will not happen.
Knowing what to refuse is half of the lesson.

## How this project was made

There are ways to organize work, and they have names. In short, and each with a place to read more:

**Waterfall.** The work goes down in steps, each one finished before the next: understand, design, build, test, deliver. The plan is approved at the start, and changing it later is expensive, so there is a lot of care before the first line. It fits where going
back is impossible or very expensive, such as a bridge. It hurts when you only find out at the end that you built the wrong thing. [More](https://en.wikipedia.org/wiki/Waterfall_model).

**Agile.** Not a method but a set of values, written in 2001: people over processes, software that works over documents, working with the client over arguing about the contract, and answering to change over following the plan. In practice: deliver a small part, show it, learn, choose the next. It
fits when nobody knows the whole answer yet. It hurts when it becomes an excuse for having no plan. [The manifesto](https://agilemanifesto.org/).

**Scrum.** One way to be agile, with a rhythm. The work goes in *sprints*, cycles of a month or less, each with a goal. Three roles: who decides what is worth most (the Product Owner), who builds (the Developers) and who takes care of the process (the Scrum Master). A list of everything that is wanted, a piece of it for
this sprint, a short meeting every day, and at the end one to show the result and one to improve. New ideas wait for the next sprint. It fits a team with one product. It hurts when only the meetings are left. [The guide](https://scrumguides.org/scrum-guide.html).

**Kanban.** The work is on a board, in columns such as "to do", "doing" and "done", and the main rule is a **limit on how much is being done at once**. Nothing new starts before something ends. No sprints, and the plan can change any day, as long as what was started gets finished. It fits work that
arrives all the time, such as support. It hurts without the limit, when it is only a wall full of cards. [The guide](https://kanbanguides.org/english/).

### And here?

Version 4.0 was none of them, and a bit of each.

**On the outside, waterfall.** There was a written plan before the code, with phases in an order that could not change: first freeze what the API answers, then the second database, then the second language, then the images, and this text near the end. Each phase froze something that the next one copied. Copying something that still moves
means copying it twice.

**On the inside, agile.** Each phase was a small delivery: built, tested, reviewed and merged on its own. And the plan changed on the way, a lot. The phase that recorded the answers found two bugs, so a phase "0b" was born to fix them before Go copied them. The comments in the database were an idea in the middle.
The MCP server as a service too. What was decided, and why, was written in the plan as it happened.

**In the middle, a board.** A table with one line for each phase, what it depended on, and a box to tick. A phase started only when the ones it needed were done, and some ran at the same time, when they barely touched each other.

**No Scrum.** No sprints, no roles, no daily meeting. With one person deciding, and an AI assistant that wrote much of the code in separate sessions, a daily meeting would be a person talking to a duck. Which, to be fair, also happened.

**What it cost.** Everything comes out in one release at the end. So the fixes from the first phase waited for the last one to reach whoever uses the project. The upgrade is larger, and had to be tried as a whole. And for a while, what was in `main` was not what anybody could install. With people waiting for it, smaller releases would have been
the right choice.

## Stories

### Why "dummy", and why a duck

The users are made up: dummy data. The name also nods to those old yellow books that explained hard things in plain words, with no shame in not knowing yet. This project tries to do the same with Kubernetes, locks and contracts.

And the duck is a rubber duck, the one that programmers explain their code to, line by line, until they find the bug by themselves. This one wears a tie because he also sits in the architecture meetings. He got four versions of his badge before there was a single line of Go.

### The doorman

Dependabot is a robot that proposes updates. One week it came with two, with the same green button. At the door was Jethro, which is what we call the tests that compare versions:

> — Good afternoon, I came to update uv.<br>
> — Only in the image? What about the CI?<br>
> — Well... I will come back another day.<br>
> — And who is that with you, MySQL 26.7?<br>
> — Just a small package update...<br>
> — That one does not come in. LTS only, with a badge.

It is not like it used to be, Dependabot.

The first one changed a version in one of the two places where it is written, and a test asks for both to be equal. The second looked the same, and was not: MySQL now counts its versions by year and month, and 26.7 is not one of those with long support (LTS). It would have taken the database to another line, under the name of "a package
update". Famous last words, next to "it will be quick" and "no need to test, I changed one line".

What it teaches, with no joke: a robot that updates is good company for a test that says no. One without the other is half of the work.

### The test that did not run

Go is clever: if nothing changed since the last time, it shows the old result instead of running the test again. But our recorded answers are outside Go's folder, so it does not see when they change. We broke an answer on purpose, and the tests said: passed.

On the screen, next to it, there was a small word: `(cached)`. It had been there in two reviews before, and nobody had read it. On the CI machine the tests had really run every time, as its logs show, so nothing wrong got through. The fix was one option, `-count=1`.

A test that lies is worse than none. "Passed" is not enough: look whether it ran. And the oldest ritual of the trade, close everything, clear the cache and run it again, just to be sure, was this time the right answer.

### Faith, with a way back

One script moves the whole installation from one database to the other. To trust it, we made it fail on purpose: at each step, before it, after it, and with somebody pressing Ctrl-C in the middle. 38 times. Then 20 more, each one interrupted at a different moment. In all of them, the system came back by itself on the old database. Around the twentieth of that last round, it was clear that the work asked for a bit of XGH
in the blood, or for faith. One of the rules below comes from there.

## The manifesto

With due solemnity, the rules of eXtreme OverKill engineering:

1. **"Thou shalt request, in an age yet to come, that which the current sprint hath already solved."**<br>
   *Proverb in archaic English.* In today's: one day you would ask for it, so it is already done.
2. **All overkill is pointless, until it finds its first bug.**
3. **Grow as much as you like, as long as the tests grow with you.**<br>
   Is it big? It is. But each piece has a test, a reason, and somebody who tried to knock it down.
4. **Have thousands of automated tests, and still ask someone to click.**
5. **Take the lock off the door, and see whether the alarm rings.** A test that never failed has not proved anything yet.
6. **`latest` is not a version. It is a mood.**
7. **XGH is having faith. XOK is having faith, and a script that rolls back by itself.**
8. **Every "Are you sure?" was written by someone nobody asked.**<br>
   Our script that changes databases asks once, and never deletes the old one: it only says where it is.
9. **In case of emergency, break the glass. Behind it there is a note: fix the CI.**

And the golden rule:

> **No deploy on a Friday night, not even with 1,400 green tests. The duck has weekends too.** 🦆

*Take the patterns, and skip the excess.* If you want to see how it all works, go to the [architecture](architecture.md). If you want to know why, go to the [decisions](adr/README.md). And if you just arrived, the [map](tree.md) shows where everything is.
