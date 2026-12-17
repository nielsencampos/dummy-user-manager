# 12. One database pod, and policies that are tested

**English** · [Português (Brasil)](0012-one-database-pod-and-tested-policies.pt-BR.md) · [Español (Latinoamérica)](0012-one-database-pod-and-tested-policies.es-419.md)

**Accepted**, in 3.0.0 for PostgreSQL, for both databases in 4.0.0 · [All decisions](README.md)

## The situation

The Helm chart has to work for whoever wants to try it in five minutes, and for whoever already has a managed database. And it creates network policies, which have a trap: on a cluster whose network does not enforce them, they are accepted, block nothing, and nobody is told.

## The options

For the database: a ready chart from somebody else, an **operator** (a program that runs the database for you, with replicas and backups), or our own small StatefulSet with the official image.

For the policies: trust the YAML, or try them.

## The decision

Our own StatefulSet, with one pod and one volume, for trying things out. For anything serious, `database.mode=external` takes the address of a managed database, or of one that an operator such as CloudNativePG runs. The chart says so instead of pretending.

The policies are tried. A script creates a cluster, installs each of the 8 combinations, and from inside the pods tries what should work and what should fail. Then it deletes the policies and checks that what was blocked now passes. Without that last part, a broken network would also look safe.

## What it costs, and what it gives

- **Nobody else's chart changes under us**, and the database runs with the same restrictions as the API: no root, and a read-only file system.
- **No replica, no failover, no backup** in the cluster. If that pod stops, the API stops.
- **The check takes about 17 minutes** and needs the internet, so it does not run on every change: only by hand, before a release and after touching the network.
- **It was proven on kind**, a cluster inside Docker. Another network plugin may behave in another way, so the [guide for EKS](../eks-rds.md#5-prove-that-the-policies-work) has a command to prove it there.
