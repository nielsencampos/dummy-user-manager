# 13. Nobody bypasses the main branch

**English** · [Português (Brasil)](0013-nobody-bypasses-the-main-branch.pt-BR.md) · [Español (Latinoamérica)](0013-nobody-bypasses-the-main-branch.es-419.md)

**Accepted**, in 4.0.0 · [All decisions](README.md)

## The situation

A change gets into `main` only through a pull request, and only when every check is green. Until 3.0.0 that rule had an exception: an admin of the repository could pass over it. The reason was good. With one person in charge, a rule
that goes wrong could lock out the only person who can fix it.

But an exception for the owner is an exception for whoever is in the biggest hurry. And this project says that nobody merges on red.

## The options

- **Keep the bypass**, and promise not to use it.
- **Ask for a second person's approval.** Better than any check, and impossible with one maintainer: nobody can approve their own pull request.
- **No bypass**, and the same rule for everybody.

## The decision

No bypass. The history helped: the last 40 changes to `main` had all passed the rule, and none had used the exception. It protected nobody, and only said that the rule was not serious.

The required approvals stay at zero, since there is nobody else to ask. Only `ci-ok` has to be green, and it waits for all the other checks.

## What it costs, and what it gives

- **An urgent fix waits for the CI too**, about 7 minutes. If the CI itself is broken, the first thing to fix is the CI.
- **There is still a way out, and it makes noise.** The owner can turn the whole rule off in the settings of GitHub. It is a step that somebody takes on purpose, and has to undo, and not a button next to the merge.
- **It protects from haste, and not from the owner.** Whoever can change the settings can change this one. What guards against a stolen account is the login of GitHub.
- **The rule is in code**, in [`infra/github/main.tf`](../../infra/github/main.tf), so putting the exception back is a change that everybody can see.
