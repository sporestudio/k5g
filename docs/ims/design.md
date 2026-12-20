# Phase 2 design: IMS on Kubernetes

This page is the design of Phase 2. It records what will be built, how it
is deployed, and why. It was written before the implementation started, so
it describes the plan: each section will be updated as the pieces land, and
anything that turns out differently will be corrected here.

Versions were checked in December 2026.

## Goals and scope

**Goal:** run a functional IMS core on the Phase 1 cluster, deployed the way
production telco platforms on Kubernetes are deployed: Helm charts for each
network function, and a GitOps repository that declares what runs in each
cluster. Then use it to study SIP, Diameter and RTP traffic with Wireshark.

In scope:

- **P-CSCF, I-CSCF and S-CSCF** with Kamailio.
- **HSS** with PyHSS (Cx interface over Diameter).
- **Media anchoring** with RTPEngine, driven by the P-CSCF.
- **IMS DNS** for the IMS domain.
- **Platform services** the network functions need: storage, a database
  operator, a secrets manager and the sync of secrets into the cluster.
- **Registration and calls** between test user agents, with SIP Digest
  authentication first.
- **NetworkPolicies** (Calico) that allow only the expected flows.

Out of scope for Phase 2, possibly later:

- 5G core (AMF, SMF, UPF and friends). The IMS domain name already follows
  3GPP naming, so a 5G core can be added later without renaming.
- IPsec between UE and P-CSCF (`ims_ipsec_pcscf`), Rx and QoS (PCRF/PCF),
  charging (Ro/Rf), application servers (Sh, MMTel), ENUM, emergency calls.
- High availability and multi-node scheduling: the cluster has one node.
- The RTPEngine kernel forwarding module (it needs a DKMS module on the
  node). RTPEngine runs in userspace mode.

## Two repositories

Phase 2 follows the model used in production telco platforms: the code that
builds the software is separate from the declaration of what runs where.

| Repository | Contains | Who reads it |
| --- | --- | --- |
| `k5g` (this one) | Ansible for the cluster, Helm charts, container images of our own, our tools, documentation, later the operator | Developers, CI |
| `k5g-gitops` | Flux configuration per cluster: which charts, which versions, which values | Flux, running in the cluster |

[`k5g-gitops`](https://github.com/sporestudio/k5g-gitops) is **public**, so
Flux reads it over HTTPS without credentials. Locally it is cloned next to
this repository (`../k5g-gitops`).
Nothing secret is ever stored in it: secrets live in OpenBao (see
[Secrets](#secrets)).

### Layout of `k5g`

New top-level directories (created when the first file lands in them):

```text
k5g/
├── infra/      # Phase 1 Ansible (unchanged name), plus a flux role
├── charts/     # Helm charts of our own: kamailio, rtpengine, pyhss
├── images/     # Dockerfiles that package upstream software: rtpengine, pyhss
├── tools/      # Our own code, each tool with its own Dockerfile and tests
├── tests/      # End-to-end scenarios (SIPp)
└── docs/ims/   # Phase 2 documentation (this page)
```

The split between `images/` and `tools/` is deliberate: `images/` packages
software written by others, at a pinned upstream version; `tools/` holds
code written in this project, held to the [Python standard](#python-standard).

### Layout of `k5g-gitops`

The layout follows Flux's reference example
([flux2-kustomize-helm-example](https://github.com/fluxcd/flux2-kustomize-helm-example)):
shared definitions under `infrastructure/` and `apps/`, and one folder per
cluster under `clusters/`. Today there is a single cluster, `lab`.

```text
k5g-gitops/
├── clusters/
│   └── lab/
│       ├── flux-system/              # Flux components and the sync of this repo
│       ├── infrastructure.yaml       # Flux Kustomizations, in dependency order
│       └── apps.yaml                 # Flux Kustomization of the IMS, with the lab's values (domain, IPs)
├── infrastructure/
│   ├── controllers/                  # HelmReleases: local-path, ESO, mariadb-operator
│   │   ├── base/
│   │   └── lab/
│   └── configs/                      # What needs the controllers' CRDs: OpenBao, its key and its store
│       ├── base/
│       └── lab/
└── apps/
    ├── base/ims/                     # HelmReleases and data objects of the IMS
    └── lab/                          # The lab's selection of the IMS, and its subscribers
```

The `base`/`lab` split costs little with one cluster, and it is what lets a
second cluster (for example a multi-node one) reuse every component with its
own values.

## Git model

Both repositories use **merge commits only, never squash**, and
[Conventional Commits](https://www.conventionalcommits.org/). Full rules are
in [Development: Git workflow](../development.md#git-workflow). In short:

| | `k5g` | `k5g-gitops` |
| --- | --- | --- |
| Long-lived branches | `main` (releases), `dev` (integration) | `main` only: the folder per cluster replaces branch per environment |
| Topic branches | `feat/`, `fix/`, `chore/`, `docs/`, `cicd/`, from `dev` | Short branches from `main` |
| Commit style | `feat: Add kamailio chart` | Scope = cluster: `feat(lab): Deploy PyHSS` |
| Release tags | `vX.Y.Z` on `main` (`v0.2.0` closes Phase 2), optional `vX.Y.Z-rc.N` | `vX.Y.Z` at phase close, matching `k5g` |
| Chart tags | `<chart>-<version>` (for example `kamailio-0.3.1`), created by CI | None |

Tags are annotated and never moved or deleted. A chart's `version` in
`Chart.yaml` follows SemVer and is bumped on **every** change to the chart;
`appVersion` is the version of the software it deploys.

## How charts reach the cluster

Two stages. Stage 1 lets the work start without CI; stage 2 is the target and
part of the Phase 2 definition of done.

| Stage | Chart source in Flux | Versioning |
| --- | --- | --- |
| 1. Development | `GitRepository` on `k5g`, branch `dev`, path `charts/<name>` | `reconcileStrategy: ChartVersion`: Flux only rebuilds the release when `version` in `Chart.yaml` changes, which enforces the bump rule |
| 2. Target | CI packages each chart and pushes it as an OCI artifact to GHCR; `k5g-gitops` pins the exact version | Changing what runs = a commit in `k5g-gitops`, reviewable and revertible |

Stage 2 is the production pattern: the gitops repository never follows a
branch, it pins artifacts.

## Bootstrap

Flux is installed **without** `flux bootstrap`:

1. The Flux manifests are generated once with `flux install --export` and
   `flux create source git ... --export`, and committed to
   `k5g-gitops/clusters/lab/flux-system/`.
2. A new Ansible role, `flux`, runs after `control_plane` and applies those
   manifests, read from `main` of the public repository, once: on the first
   install, or if Flux is missing.
3. From then on, Flux reconciles everything else from Git, itself included:
   `gotk-sync.yaml` follows `main`, and `flux-system/` is part of what it
   applies. Ansible never re-applies its copy, which would roll back a Flux
   upgrade made in Git.

The bootstrap reads `main`, not a pinned tag: the manifests only matter on
the first install, and Flux replaces them with whatever `main` holds a
minute later. Pinning them would only make the two disagree. See
[Role: flux](../roles/flux.md).

**Why not `flux bootstrap github`:** it needs a GitHub token with write
access, and it writes a deploy key into the repository. That breaks the
Phase 1 promise: anyone can clone and build the lab. Flux in this lab only
reads, so it needs no credentials at all. The trade-off: upgrading Flux means
regenerating the manifests by hand (with bootstrap it is the same command
again).

`make up` keeps working as before and, at the end, the cluster converges to
what `k5g-gitops` declares.

## Platform components

Installed by Flux, from `infrastructure/`, before any IMS component.

| Component | Version | Role in the lab |
| --- | --- | --- |
| Flux | v2.10.2 | GitOps controllers |
| local-path-provisioner | v0.0.39 | Dynamic `PersistentVolume`s on the node's disk; default `StorageClass` |
| External Secrets Operator (ESO) | chart 2.15.0 | Syncs secrets from OpenBao into Kubernetes `Secret`s, and generates passwords |
| OpenBao | 2.7.3 (chart 0.30.8) | Source of truth for every secret |
| mariadb-operator | 26.10.2 | Manages MariaDB instances, databases, users and grants as CRs |

### local-path-provisioner

The cluster has no storage provisioner today, so any `PersistentVolumeClaim`
stays `Pending`. local-path-provisioner fills the gap for a single node:

1. A pod creates a PVC with `storageClassName: local-path` (or none, once it
   is the default class).
2. The class uses `volumeBindingMode: WaitForFirstConsumer`, so nothing
   happens until the scheduler picks a node for the pod.
3. The provisioner then runs a short-lived **helper pod** on that node, which
   creates a directory under `/opt/local-path-provisioner/`.
4. It creates a `hostPath` PV for that directory, with a `nodeAffinity` to
   the node, and binds it to the PVC.
5. When the PVC is deleted, reclaim policy `Delete` runs another helper pod
   that removes the directory.

Limits to keep in mind: `ReadWriteOnce` only, the requested size is **not
enforced** (a volume can fill the node's disk), and the data dies with the
node. That is acceptable for a disposable lab and it is why production
clusters use a real CSI driver instead.

The upstream Helm chart is not published to a chart repository, only kept in
the upstream Git repository (`deploy/chart/local-path-provisioner`), so Flux
reads it through a `GitRepository` pinned to the `v0.0.39` tag.

### OpenBao and External Secrets

```text
OpenBao (KV v2)  ──►  ClusterSecretStore  ──►  ExternalSecret  ──►  Secret  ──►  pod
 source of truth       how ESO reaches it       what to fetch       created by ESO
                       (Kubernetes auth)
```

[OpenBao](https://openbao.org/) is the open source (MPL 2.0) fork of
HashiCorp Vault, with the same API. ESO talks to it through its Vault
provider.

- OpenBao stores its data with integrated storage (Raft) on a local-path
  volume, so secrets survive a pod restart.
- ESO authenticates with the Kubernetes auth method (its service account
  token), not with a static token. The token carries the audience `openbao`,
  so the Kubernetes API rejects it if it leaks. ESO can read and write
  secrets, but not delete them.
- Secrets live in the KV v2 mount `kv`, under `<namespace>/<component>`.
- Traffic to OpenBao is plain HTTP. It never leaves the single node; a
  multi-node cluster needs TLS here.
- Each component declares the `ExternalSecret`s it needs in `k5g-gitops`.
  The `Secret` objects themselves never appear in Git.

**First start and restarts.** An OpenBao server starts sealed: its data is
encrypted and the key is only in memory. Three pieces make the lab come up
on its own, also after a VM reboot:

1. **The seal key.** An ESO `Password` generator creates a 32-character key
   and an `ExternalSecret` keeps it in a `Secret`, with
   `refreshPolicy: CreatedOnce` and `target.immutable: true`. This needs ESO
   but not OpenBao, so ESO is deployed first.
2. **Automatic unseal.** OpenBao mounts that `Secret` and reads it with
   `seal "static"`, at every start.
3. **Self-initialization.** The `initialize` stanza of its configuration runs
   on the first start only. It enables KV v2 and the Kubernetes auth method, and
   writes the policies and roles of ESO and of the administrator. OpenBao
   then revokes the root token, so none is stored.

**Passwords.** A `PushSecret` with a generator and
`updatePolicy: IfNotExists` writes a random password to OpenBao once, and
never overwrites it.

**Administration.** There is no root token. An administrator gets a
short-lived token by logging in with a Kubernetes service account bound to
the administrator role, and uses it in the CLI or the UI, reached with
`kubectl port-forward`
([Administer OpenBao](../operations.md#administer-openbao)).

Keeping the seal key inside the cluster it protects defeats the purpose of
sealing. This is acceptable only because the lab is disposable and holds no
real secrets; production uses auto-unseal with a KMS or an HSM.

### mariadb-operator

Instead of a database chart, the lab declares databases as custom resources:
a `MariaDB` object for the server, and `Database`, `User` and `Grant` objects
per consumer. Passwords come from `Secret`s created by ESO
([decision 21](../design-decisions.md#21-mariadb-operator-instead-of-a-database-chart)).

There is **one MariaDB instance** shared by the IMS, with a separate database
and user per network function. A production network gives each function its
own instance; one instance saves memory on an 8 GiB VM, and the per-function
users keep the access boundaries.

Consumers:

| Database | Used by | Content |
| --- | --- | --- |
| `pyhss` | PyHSS | Subscribers, authentication vectors, IMS profiles |
| `icscf` | Kamailio I-CSCF | The list of S-CSCFs and their capabilities |

The P-CSCF and S-CSCF keep their registration state in memory. A restart
forces the user agents to register again, which is fine for a lab.

As built:

- **Server:** MariaDB 12.3.4, the LTS series, at `mariadb.ims.svc:3306`, with
  a 1 GiB local-path volume. The image is pinned by tag only: the operator
  reads the version from the tag and documents `<image>:<tag>` as the only
  supported format.
- **Passwords:** one `PushSecret` per credential writes a generated password
  to OpenBao once, and one `ExternalSecret` reads it back into its own
  `Secret` (key `password`):

  | Secret | OpenBao path and property | Used by |
  | --- | --- | --- |
  | `mariadb-root` | `ims/mariadb`, `root-password` | mariadb-operator |
  | `pyhss-database` | `ims/pyhss`, `database-password` | mariadb-operator (user `pyhss`), later PyHSS |
  | `icscf-database` | `ims/icscf`, `database-password` | mariadb-operator (user `icscf`), later the I-CSCF |

- **Access:** each user has `ALL PRIVILEGES` on its own database and nothing
  else.
- **Removing an object from Git:** a `Database` is kept (`cleanupPolicy: Skip`),
  so data is never dropped by mistake; a `User` and its `Grant` are deleted.
- **The CRDs** carry `helm.sh/resource-policy: keep`. Deleting a CRD deletes
  every object of its kind, so without it an uninstall of the CRD chart would
  delete the server and its data.

## IMS components

```text
 Host 192.168.56.1               Node k8s-master 192.168.56.10
 ─────────────────               ───────────────────────────────────────────────
                                 host network
 UE (SIPp, softphone) ── SIP ──► P-CSCF :5060 ──── ng ────► RTPEngine
                      ◄─ RTP ──────────────────────────────► UDP 20000-20100
                                   │
                                 ──┼─────────────────────────────────────────────
                                   │ SIP         pod network, namespace ims
                                   ▼
                                 I-CSCF :4060 ── Cx ──┐
                                   │                  ▼
                                   │ SIP            PyHSS :3868 ──► MariaDB
                                   ▼                  ▲    └──────► Valkey
                                 S-CSCF :6060 ── Cx ──┘

                                 ims-dns (CoreDNS) resolves the IMS domain
```

The drawing shows the REGISTER path. After registration, the P-CSCF sends
requests straight to the S-CSCF recorded for the user.

| Function | Software | Image | Chart |
| --- | --- | --- | --- |
| P-CSCF | Kamailio 6.1.6 | `ghcr.io/kamailio/kamailio:6.1.6-trixie` | `charts/kamailio` (role `pcscf`) |
| I-CSCF | Kamailio 6.1.6 | same | `charts/kamailio` (role `icscf`) |
| S-CSCF | Kamailio 6.1.6 | same | `charts/kamailio` (role `scscf`) |
| HSS | PyHSS 2.0.2 | Own build, `images/pyhss` | `charts/pyhss` |
| Media relay | RTPEngine 12.5.1.31 | Own build, `images/rtpengine` | `charts/rtpengine` |
| IMS DNS | CoreDNS | Upstream | Upstream CoreDNS chart, values in `k5g-gitops` |
| PyHSS queue | Valkey 9.2.2 | `valkey/valkey:9.2.2` | Sidecar in `charts/pyhss` |
| Database | MariaDB 12.3.4 | `mariadb:12.3.4` (official, LTS) | CRs in `k5g-gitops` |

### Kamailio: P-CSCF, I-CSCF and S-CSCF

The three CSCFs are the same program with different modules and routing
logic. One chart deploys any of them: the `role` value selects the
configuration, and `k5g-gitops` declares three releases of the same chart.

- **P-CSCF** (port 5060): the UE's first contact. It anchors media in
  RTPEngine, remembers which UE registered through it, and forwards to the
  I-CSCF (on REGISTER) or to the S-CSCF recorded at registration.
- **I-CSCF** (port 4060): the entry point of the home network. It asks the
  HSS which S-CSCF serves a user (UAR/UAA for REGISTER, LIR/LIA for calls)
  and forwards there.
- **S-CSCF** (port 6060): the registrar and the session controller. It
  fetches authentication vectors from the HSS (MAR/MAA), challenges the UE,
  stores the registration (SAR/SAA), and routes calls between users.

The official Kamailio image already ships the IMS modules (`cdp`,
`cdp_avp`, `ims_auth`, `ims_icscf`, `ims_registrar_scscf`,
`ims_registrar_pcscf`, `ims_usrloc_*`, `ims_isc`, `ims_dialog`,
`db_mysql`, `rtpengine`, `tls`), so no own Kamailio image is needed. The
configuration starts from Kamailio's `misc/examples/ims` and from
[docker_open5gs](https://github.com/herlesupreeth/docker_open5gs). Files
derived from them keep their upstream license header and attribution.

### PyHSS

[PyHSS](https://github.com/pyhss/pyhss) is a Python HSS. Version 2.0.2 is a
set of services that talk through Redis: `diameter` (the Diameter peer on
port 3868), `hss` (the logic), `api` (REST with Swagger on port 8080),
`metrics`, `log` and `geored`. It stores subscribers through SQLAlchemy, so
it can use MariaDB instead of its default SQLite. Valkey, the BSD-licensed
fork of Redis, provides the Redis protocol.

[`charts/pyhss`](../../charts/pyhss/README.md) runs `diameter`, `hss`, `api`
and `metrics`, with Valkey as a sidecar, in one pod
([decision 22](../design-decisions.md#22-pyhss-and-valkey-in-one-pod)). The lab
does not need `log` (every service already logs to its standard output) or
`geored`. PyHSS reads its database password only from its configuration file,
so an init container writes that file to a volume in memory, with the password
from a `Secret`.

The code implements the Cx answers the CSCFs need: UAA, SAA, LIA, MAA and
RTR. For MAR it supports **Digest-AKAv1-MD5** and **Digest-MD5**.

The upstream image only has a `latest` tag. `images/pyhss` builds a
versioned image (`2.0.2-r1`) from the `2.0.2` Git tag, so every deployment
is reproducible. The build also fixes a gap found while writing it: PyHSS
2.0.2 has no MySQL driver among its requirements, so its own image cannot use
MariaDB; ours adds `mysqlclient`. PyHSS is AGPL-3.0: the image is built from
unmodified public source, and its README says where that source is. See
[`images/pyhss`](../../images/pyhss/README.md).

Subscribers are created through the PyHSS REST API by
`tools/hss-provisioner`, run as a Kubernetes Job. The list of subscribers
(IMSI, MSISDN, IMPU) lives in `k5g-gitops`; their keys (Ki, OPc) live in
OpenBao. The tool is idempotent: it creates what is missing and updates what
differs.

### RTPEngine

RTPEngine relays the RTP of every call, so media crosses a known point
whatever the UEs' addresses are. The P-CSCF drives it over the `ng`
control protocol (UDP).

There is no maintained upstream image. `images/rtpengine` packages the
Debian trixie build (`12.5.1.31-1+deb13u1`, image `12.5.1.31-r1`). It runs
in userspace mode: the kernel module would need building on the node. See
[`images/rtpengine`](../../images/rtpengine/README.md).

## Network design

### Addressing and the IMS domain

| Item | Value |
| --- | --- |
| PLMN | MCC 001, MNC 01 (the 3GPP test network) |
| IMS domain | `ims.mnc001.mcc001.3gppnetwork.org` |
| Host-facing address | `192.168.56.10` (node InternalIP, host-only network) |
| SIP ports | P-CSCF 5060, I-CSCF 4060, S-CSCF 6060 (UDP and TCP) |
| Diameter | 3868/TCP (PyHSS) |
| RTP range | UDP 20000-20100, outside the NodePort range |

### Why the P-CSCF and RTPEngine use `hostNetwork`

The UEs run on the host and reach the cluster at `192.168.56.10`. The usual
ways to expose a pod (NodePort, LoadBalancer) translate addresses, and SIP
does not survive that well:

- **SIP carries addresses inside the messages** (`Via`, `Contact`,
  `Record-Route`, SDP). Behind NAT, the P-CSCF would see the translated
  source and write the wrong addresses.
- **RTP needs a port range.** A Service exposes individual ports, not a
  range of hundreds.
- **5060 is outside the NodePort range** (30000-32767).

So the two functions that face the UE use `hostNetwork: true`: they bind
directly on the node's `192.168.56.10`, which the pod learns from the
downward API (`status.hostIP`). This is the common pattern for SBCs on
Kubernetes when no CNI-level alternative (Multus with SR-IOV or macvlan) is
available. Its costs: one P-CSCF per node, port conflicts are possible, and
NetworkPolicies do not apply to host-network pods.

The I-CSCF, S-CSCF, PyHSS and DNS stay on the pod network with ClusterIP
Services: only the CSCFs and the HSS talk to them.

The node firewall (`common_firewall_state`) is disabled in the lab. If it is
enabled, the `common` role must also open 5060 and the RTP range.

### IMS DNS

IMS nodes find each other by name (`scscf.ims.mnc001.mcc001.3gppnetwork.org`),
and the HSS returns the S-CSCF name in UAA. The cluster DNS cannot serve that
domain without editing the CoreDNS configuration that kubeadm manages, and
kubeadm resets it on upgrades.

The lab runs a **second CoreDNS** (`ims-dns`) with:

- a `rewrite` rule mapping `<name>.ims.mnc001.mcc001.3gppnetwork.org` to the
  Service `<name>.ims.svc.cluster.local`, so no IP is written by hand;
- an explicit record for `pcscf`, pointing to the node IP (it is not behind
  a Service);
- forwarding of every other name to the cluster DNS;
- a **fixed ClusterIP** inside the Service CIDR (for example `10.96.0.53`,
  away from kube-dns at `10.96.0.10`).

The CSCF pods use `dnsPolicy: None` with `ims-dns` as their name server. NAPTR
and SRV records are not needed for Phase 2: every hop is configured by name.

### NetworkPolicies

Once the flows work, the `ims` namespace gets a default-deny policy plus one
allow rule per expected flow (SIP between the CSCFs, Cx to PyHSS, PyHSS to
MariaDB, DNS). This is the first real use of Calico's
NetworkPolicy support.

## Secrets

| Secret | Created by | Consumed by |
| --- | --- | --- |
| OpenBao static seal key | ESO `Password` generator, once | OpenBao only |
| OpenBao root token | OpenBao, which revokes it after its first start | Nobody |
| MariaDB root and per-user passwords | ESO `PushSecret` with a generator, once | mariadb-operator, PyHSS, I-CSCF |
| Subscriber keys (Ki, OPc) | To be decided with `hss-provisioner`; the generator can produce them (`encoding: hex`) | `hss-provisioner` |

Everything the lab needs to start is declared in `k5g-gitops`, so a new
cluster creates its own secrets. A secret typed in the OpenBao UI exists only
in that cluster: use the UI to look at secrets and to experiment.

Test subscriber keys are not real secrets, but they go through OpenBao
anyway, because the point is to practise the same path a real key would take.

## Python standard

`hss-provisioner` will be the first Python tool. Each tool
lives in `tools/<name>/` with its own `pyproject.toml`, `src/` layout, tests
and Dockerfile. They follow a strict standard. Its lint and type-check
configuration lives in the root `pyproject.toml` and already applies to the
Claude Code hooks in `.claude/hooks/`:

| Area | Rule |
| --- | --- |
| Version | Python 3.12, the version of the project toolchain |
| Lint | Ruff with `select = ["ALL"]`, minus only the rules that conflict with the formatter or each other, each exclusion justified in a comment |
| Format | `ruff format` |
| Types | Pyright in `strict` mode, no unexplained `type: ignore` |
| Tests | pytest, coverage at or above 90 % |
| Docstrings | Google style, on every public module, class and function |
| Gate | pre-commit hooks locally (Pyright from each tool's own virtualenv), and the Tools workflow in CI: Pyright, pytest, image build and smoke test |
| Image | Tagged with the `version` of the tool's `pyproject.toml` (SemVer), pushed to GHCR from `dev`; tags are immutable, so any change to the code bumps it |

## Testing

Tests run from the host, which plays the role of the UE network, against
`192.168.56.10:5060`. Scenarios live in `tests/sipp/`.

1. **Registration.** A SIPp REGISTER with Digest-MD5 credentials. Expected:
   `401` with a challenge (after MAR/MAA on Cx), then `200 OK` (after
   SAR/SAA).
2. **Call.** Two registered UEs; one calls the other. Expected: the INVITE
   crosses P-CSCF, S-CSCF and back, SDP is rewritten by RTPEngine, and RTP
   flows through the node.
3. **AKA.** The same registration with Digest-AKAv1-MD5 (SIPp supports AKA
   credentials), the method real phones use.

Capture: `tcpdump -i any` on the node sees the host-network traffic and the
pod veth interfaces, and can stream straight into Wireshark on the host
(`ssh ... tcpdump -w - | wireshark -k -i -`). Ports 4060 and 6060 need
Wireshark's *Decode As SIP*.

## Resource budget

Rough estimate for the 8 GiB VM, to be measured with `kubectl top` as
components land:

| Group | Memory (approx.) |
| --- | --- |
| Kubernetes control plane and Calico | 1.8 GiB |
| Flux, ESO, OpenBao, mariadb-operator, local-path | 0.9 GiB |
| MariaDB | 0.5 GiB |
| PyHSS (four Python services) and Valkey | 0.7 GiB |
| Kamailio x3, RTPEngine, ims-dns | 0.4 GiB |
| **Total** | **about 4.3 GiB** |

PyHSS and Valkey used about 230 MiB, idle, in a test with Docker. If the
estimate proves wrong, the lever is the VM size in the `Vagrantfile`.

## Pitfalls known in advance

- **Helm templates are not YAML.** Files under `charts/*/templates/` contain
  Go template syntax, so yamllint, the `check-yaml` hook and ansible-lint
  reject them. The three skip that path, and `make charts` validates the charts
  with `helm lint` and `helm template | kubeconform` instead.
- **Kamailio's Diameter peers are configured by FQDN.** The `cdp` module
  must resolve the HSS name and present a matching Origin-Host and Realm.
  A mismatch fails silently from the SIP side: the REGISTER just times out.
- **The I-CSCF database needs its schema.** Kamailio does not create
  tables; the chart must load the I-CSCF schema idempotently before the
  pod starts.
- **The P-CSCF must bind the host-only address.** The node also has the
  VirtualBox NAT address `10.0.2.15`; binding all interfaces makes Kamailio
  advertise the wrong one in `Via` and `Record-Route`.
- **Digest-MD5 in PyHSS.** The code returns the subscriber's Ki as the digest
  credential. Whether the S-CSCF treats it as a password or as HA1 is
  confirmed with the first REGISTER, before writing the provisioning tool's
  final data model.
- **OpenBao's `initialize` stanza runs once.** Editing it later changes
  nothing in a cluster that already started. If it fails halfway, the root
  token is already revoked: delete the volume and start again.
- **Losing the static seal key loses every secret.**
  `refreshPolicy: CreatedOnce` is not enough to protect it: tested on the lab,
  ESO generated a new key when the `ExternalSecret` was deleted and created again. With
  `creationPolicy: Orphan` the `Secret` outlives its `ExternalSecret`, and
  with `target.immutable: true` ESO never replaces its value.

## Implementation plan

Small PRs, in this order. Each one is deployed on the VM and passes the
checks before the next starts.

| # | Repository | Branch | Content |
| --- | --- | --- | --- |
| 1 | `k5g` | `docs/phase2-design` | This page, updated roadmap and Git workflow |
| 2 | `k5g` | `cicd/35-lint-workflow` | GitHub Actions running the pre-commit hooks |
| 3 | `k5g-gitops` | `feat/36-flux-system` | Repository skeleton, Flux manifests for `lab` |
| 4 | `k5g` | `feat/36-flux-role` | Ansible role `flux`, applies `flux-system` from `k5g-gitops` |
| 5 | `k5g-gitops` | `feat/1-local-path`, `feat/5-ims-dns`, `feat/3-external-secrets`, `feat/4-mariadb-operator` | local-path-provisioner, `ims-dns`, ESO, mariadb-operator and the MariaDB server with its databases |
| 6 | `k5g` | `feat/58-openbao` | Switch from Vault to OpenBao; retire `tools/vault-bootstrap` |
| 7 | `k5g-gitops` | `feat/2-openbao` | OpenBao and its seal key, `ClusterSecretStore` |
| 8 | `k5g` | `feat/37-ims-images` | `images/pyhss`, `images/rtpengine`, CI build and push to GHCR |
| 9 | `k5g` | `feat/6-pyhss-chart`, then `tools/hss-provisioner` | `charts/pyhss`, `tools/hss-provisioner` |
| 10 | `k5g-gitops` | `feat/ims-data-hss` | PyHSS and subscribers |
| 11 | `k5g` | `feat/kamailio-chart` | `charts/kamailio` with the I-CSCF and S-CSCF roles |
| 12 | `k5g-gitops` | `feat/ims-icscf-scscf` | I-CSCF and S-CSCF releases |
| 13 | `k5g` | `feat/pcscf-rtpengine` | P-CSCF role, `charts/rtpengine` |
| 14 | `k5g-gitops` | `feat/ims-pcscf-rtpengine` | P-CSCF and RTPEngine releases |
| 15 | `k5g` | `test/sipp-scenarios` | Registration, call and AKA scenarios; capture guide |
| 16 | `k5g-gitops` | `feat/network-policies` | Default deny and allowed flows in `ims` |
| 17 | both | `cicd/oci-charts` | Stage 2: charts published to GHCR, versions pinned in `k5g-gitops` |
| 18 | both | release | `v0.2.0` |

## Open questions

Decided during implementation, and recorded here when they are:

- **Valkey packaging.** Decided: a sidecar in the PyHSS pod, no separate chart
  ([decision 22](../design-decisions.md#22-pyhss-and-valkey-in-one-pod)).
- **Digest-MD5 credential format** in PyHSS (see
  [Pitfalls](#pitfalls-known-in-advance)).
- **Measured resource use** against the [budget](#resource-budget).
