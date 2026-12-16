# 10. The breach check fails open

**English** · [Português (Brasil)](0010-the-breach-check-fails-open.pt-BR.md) · [Español (Latinoamérica)](0010-the-breach-check-fails-open.es-419.md)

**Accepted**, since 3.0.0 · [All decisions](README.md)

## The situation

A password that appeared in a leak is the first one that an attacker tries. [Pwned Passwords](https://haveibeenpwned.com/Passwords) knows hundreds of millions of them, and can be asked without telling it the password. But it
belongs to somebody else, on the internet. What if it does not answer?

## The options

- **Refuse the new password** (fail closed). Nobody sets a weak password, and an outage of theirs stops our admins, perhaps in the middle of an incident.
- **Accept it, with a warning** (fail open).
- **Keep a copy of the list here.** No dependency, and many gigabytes to store and to update.

## The decision

Accept, and write a warning in the log. The check protects from a bad choice, not from an attack in progress. It has 3 seconds for each step, and can be set to refuse (the default), to warn only, or to send nothing.

A rule about who may get in must do the opposite, and fail closed. The difference is what is lost in each case.

## What it costs, and what it gives

- **An outage of somebody else is never an outage here.**
- **A silent hole, if nobody reads the log.** It happened: in a cluster with only IPv6, the chart's network rule did not let this call out, so the check would have accepted everything. Reading the rules found it, and not an alarm. It is fixed.
- **It is the only call from the API to the internet**, and the network rules have to allow it.
