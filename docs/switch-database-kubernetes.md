# Move to the other database on Kubernetes

**English** · [Português (Brasil)](switch-database-kubernetes.pt-BR.md) · [Español (Latinoamérica)](switch-database-kubernetes.es-419.md)

How to take an installation of the Helm chart from PostgreSQL to MySQL, or back, with its data: users, sessions, personal
tokens and invites. Nobody has to log in again. With Docker Compose, use
[the script](../README.md#with-docker-compose) instead.

The chart does the work. While `copyFrom.mode` is set, it runs the old database next to the new one, and a Job that
creates the tables and copies everything. The NetworkPolicies let only that Job reach both. The old database is only read.

The API is stopped meanwhile: about a minute with few users. The copy itself took 22 to 40 seconds with 100,000 users.

## Before you start

- **The same version.** Upgrade the chart first, on the database that you have now, and only then move.
- **A backup** of the old database, as before any change to it.
- **These commands as short names**, to follow the steps:

  ```bash
  alias k='kubectl --namespace dummy-user-manager'
  up() {
    helm upgrade dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
      --version 4.0.1 --namespace dummy-user-manager --reset-then-reuse-values --wait --timeout 20m "$@"
  }
  ```

- **The number of the revision that works now**, the last one of `helm history dummy-user-manager -n dummy-user-manager`: it is the
  way back.

## The steps

From PostgreSQL to MySQL, both in the cluster. For the opposite direction, change `mysql` to `postgresql` in steps 2 and 3, and mind what step 4 deletes.

1. Stop the API, and wait until its pods are gone. What it wrote after the copy started would be left behind, so the chart
   refuses the next step until then:

   ```bash
   up --set replicaCount=0
   k wait --for=delete pod --selector app.kubernetes.io/component=api --timeout=60s
   ```

2. Start the new database and copy:

   ```bash
   up --set database.engine=mysql --set copyFrom.mode=local --wait-for-jobs
   k logs --selector app.kubernetes.io/component=copy --container migrate-db
   ```

   The log has a line for each table and ends by saying that every row was read back and compared. Its advice about
   `.env` is for Docker.

   **If this step ends in an error, go back** ([below](#if-something-goes-wrong)) and start again, even if the Job ends well a bit
   later. After an upgrade that failed, Helm takes the values from before it, with the old database.

3. Start the API on the new database, with the number of replicas that you had:

   ```bash
   up --set copyFrom.mode= --set replicaCount=2 --set database.engine=mysql
   ```

   It says the new database again on purpose: the chart refuses to start the API on the other one.

4. Log in and look around. The old database no longer runs, but its volume and its Secret are still there. Once you are sure that you
   will not need them, you can delete them, and there is no way back from that.

   First see which database the API is on. This has to say the **new** one, `engine: mysql`, or `engine: postgresql` in the opposite direction:

   ```bash
   helm get values dummy-user-manager --namespace dummy-user-manager --all | grep engine:
   ```

   Then delete the **old** one, with only the two lines of your direction:

   ```bash
   # From PostgreSQL to MySQL: the old one is PostgreSQL
   k delete pvc data-dummy-user-manager-postgres-0
   k delete secret dummy-user-manager-postgres

   # From MySQL to PostgreSQL: the old one is MySQL
   k delete pvc data-dummy-user-manager-mysql-0
   k delete secret dummy-user-manager-mysql
   ```

## When one of them is outside the cluster

The steps are the same. The second one changes, and the third one repeats its `database` and `externalDatabase` values. First make the Secrets with the URL and the CA of the external
database, as in [External database](../README.md#external-database-databasemodeexternal).

| From | To | What step 2 sets |
|---|---|---|
| In the cluster | External | `copyFrom.mode=local`, with `database.engine`, `database.mode=external` and `externalDatabase` for the new one |
| External | In the cluster | `copyFrom.mode=external` and the rest of `copyFrom`, with `database.engine` and `database.mode=local` |
| External | External | `copyFrom.mode=external` and the rest of `copyFrom`, with `database.engine` and `externalDatabase` for the new one |

`copyFrom` takes the same keys as `externalDatabase`: `existingSecret`, `tls.existingSecret` and `cidrs`. Use other names for the
Secrets of the new database, so that the old ones stay as they are.

From PostgreSQL in the cluster to an external MySQL, for example:

```bash
up --set copyFrom.mode=local --set database.engine=mysql --set database.mode=external \
  --set externalDatabase.existingSecret=dum-database \
  --set externalDatabase.tls.existingSecret=dum-database-ca \
  --set 'externalDatabase.cidrs={10.20.0.0/24}' --wait-for-jobs
```

## If something goes wrong

Until step 3 nothing was lost, whatever happened: go back to the revision that worked, and the API starts on the old
database, which was only read.

```bash
helm rollback dummy-user-manager <revision> --namespace dummy-user-manager --wait
```

After step 3, people already write to the new database, and the old one does not have what they wrote. To go back then, move in the
opposite direction.

| What you see | What it is |
|---|---|
| `copyFrom needs the API stopped` | Step 1 is missing, or a pod is still finishing: wait for it |
| `the Job ... has not copied the data` | Step 3 came too early, or the copy failed: its log says which. If it is left over from another move, the message has the command that deletes it |
| `the Job ... copied to ..., and database.engine is ...` | Step 3 would start the API on the old database: say the new one again, with all its values |
| `The destination is not empty` in the log | The new database has other rows, often from an older move. Rows are never merged: roll back, delete that volume (step 4) and start again |
| `database.engine=... would start on an empty database` | `copyFrom.mode` is missing in step 2 |
| `the URL in the Secret ... is not of ...` | `database.engine` says one database and the URL another |
| The Job waits and then fails to connect | The external database: its address is not in `cidrs`, or its firewall does not let the cluster in |

With Argo CD, which renders without a cluster, the chart cannot see what is running, so it cannot refuse a step
taken too early: check each one before the next.
