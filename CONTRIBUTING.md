# Contributing to k5g

Thank you for your interest. k5g is a personal project: a lab to learn
Kubernetes and telco workloads, and a public portfolio. That decides what
helps most, so please read the next section before writing code.

This guide also covers
[`k5g-gitops`](https://github.com/sporestudio/k5g-gitops), the repository that
declares what runs in the cluster;
[its own guide](https://github.com/sporestudio/k5g-gitops/blob/main/CONTRIBUTING.md)
adds what is different there. Everyone who takes part follows the
[Code of Conduct](CODE_OF_CONDUCT.md).

## What helps

- **Bug reports:** the install fails, a role is not idempotent, a page of the
  docs is wrong.
- **Small fixes:** a broken link, a wrong command, a bug with a clear cause.
- **Advice:** a better way to do something, above all on Kubernetes, IMS or
  Ansible. An issue is enough.

Writing the main pieces (the IMS charts, the operator) is how the author
learns, so a PR that implements a story of the
[roadmap](docs/roadmap.md) may be declined even if it is good. **Open an issue
before any large change.**

Report a vulnerability in private, never in an issue: see the
[security policy](SECURITY.md).

## Report a bug

[Open an issue](https://github.com/sporestudio/k5g/issues/new/choose), as a
blank one (the *Story* and *Epic* forms are for planned work). Check
[Troubleshooting](docs/troubleshooting.md) first. Include:

- what you ran, what you expected and what happened, with the error text;
- your operating system, and the versions of Vagrant and VirtualBox;
- the commit or tag, and any variable you changed.

Remove tokens, keys and passwords from logs before you paste them.

## Propose a change

1. Fork the repository and install the tooling. You need Python 3.12 and
   Poetry ([Development: Tooling](docs/development.md#tooling)):

   ```bash
   make setup   # dependencies, Ansible collections, Git hooks
   ```

2. Start a branch from `dev`, named `<type>/<issue>-<slug>`, for example
   `fix/56-k9s-link`. In `k5g-gitops`, start from `main`.
3. Make the change. Follow the conventions in
   [Development](docs/development.md), and update the docs in the same branch.
4. Check it:

   ```bash
   make lint     # every lint hook
   make syntax   # the playbook parses
   ```

   A change to a role also needs a run on the VM, because CI does not have
   one: see the
   [definition of done](docs/development.md#definition-of-done-for-a-role).
   If you could not run it, say so in the PR.
5. Open a pull request into `dev` (`main` in `k5g-gitops`). Say what changes,
   why, and how you tested it.

## What a pull request needs

- One topic, and as small as it can be.
- Commits and title in the
  [Conventional Commits](https://www.conventionalcommits.org/) format, in
  English, with the description starting with a capital letter:
  `fix: Create the k9s symlink`. CI checks the format.
- Green checks. Do not bypass the hooks with `--no-verify`.
- No secrets, not even lab ones: no passwords, keys, tokens or kubeconfigs.

PRs are merged with merge commits, never squashed, so every commit stays in
the history. This is a spare-time project: an answer may take a while.

AI coding agents are welcome, and [`AGENTS.md`](AGENTS.md) has their
instructions. You are responsible for what you submit: read it, understand it
and test it.

## License

Both repositories use the [MIT license](LICENSE), and contributions are
released under it.
