# Chart: `pyhss`

[PyHSS](https://github.com/pyhss/pyhss), the Home Subscriber Server of the k5g
IMS. It answers the CSCFs over Diameter (Cx) and has a REST API to manage
subscribers.

## What it deploys

A `ConfigMap`, a `Service` and a `Deployment` with **one pod**:

| Container | Port | Role |
| --- | --- | --- |
| `render-config` (init) | – | Adds the secrets to the configuration, in a volume in memory |
| `valkey` (sidecar) | 6379, only inside the pod | Queue between the PyHSS services. Keeps nothing on disk |
| `diameter` | 3868/TCP | Diameter peer: moves messages between the sockets and the queue |
| `hss` | – | The HSS logic. Creates the database tables on the first start |
| `api` | 8080/TCP | REST API, with Swagger on `/docs/` |
| `metrics` | 9191/TCP | Prometheus metrics on `/metrics` |

[Design decision 22](../../docs/design-decisions.md#22-pyhss-and-valkey-in-one-pod)
explains why they share a pod.

## Requirements

- Kubernetes 1.37 or later (`hostnameOverride` is stable since then).
- A MariaDB database and a user with every privilege on it.
- A `Secret` with the password of that user.

## Values

[`values.yaml`](values.yaml) documents every value. The ones a release
usually sets:

| Value | Default | Purpose |
| --- | --- | --- |
| `fullnameOverride` | empty | Name of the `Service`. It must be `hss` for `ims-dns` to resolve `hss.<IMS domain>` |
| `hss.originHost`, `hss.originRealm` | the lab's IMS domain | Diameter identity. The CSCFs must be configured with the same names |
| `hss.scscfPool` | the lab's S-CSCF | S-CSCFs the HSS offers to the I-CSCF |
| `database.host` | `mariadb` | MariaDB server |
| `database.passwordSecret` | `pyhss-database`, `password` | `Secret` with the database password |
| `api.provisioningKeySecret.name` | empty | `Secret` with the key needed to change subscribers. Without it, any pod that reaches the API can |

## Good to know

- **Starting before the database is fine.** `hss` and `api` exit and the
  kubelet restarts them until MariaDB answers. A few restarts on a new cluster
  are normal.
- **A changed `Secret` does not restart the pod.** PyHSS reads its
  configuration once. After a password change:
  `kubectl -n ims rollout restart deployment hss`.
- **`logLevel: DEBUG` writes authentication vectors to the log.** Use it only
  for test subscribers.
- **There is one replica.** An upgrade stops the HSS for a few seconds; the
  CSCFs reconnect on their own.
