---
label: Security
icon: shield-lock
order: 60
---

# Security

## Public repositories

A pull request from a fork can change `runs-on` and run its code on your runners.
**The module can't prevent this.**

In every public repository where the App is installed, open **Settings**,
**Actions**, **General**, and require approval for all external contributors.
Then read the changes to workflow files before you approve a run.

Also consider:

- setting `repository_allow_list` to the repositories you mean
- [blocking private networks](guides/networking.md#block-private-networks)
- leaving `identities` empty

## What a job can do

A job has full control of its VM, including root. By default, that gets it no
further:

| | Default |
| --- | --- |
| Azure rights | None. The VM has no identity. |
| Inbound connections | Blocked, also from the same network |
| Outbound connections | Open. Restrict them with `runner_security_rules`. |
| Other jobs | Separate, as every job gets a new VM |
| SSH | Blocked, and nobody has a key unless you set `admin_ssh_public_key` |

If you give a configuration `identities`, **every** job that it runs can act as
them. To sign in to Azure from a job, prefer
[OpenID Connect](https://docs.github.com/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-azure),
which can be limited to a repository, branch or environment.

With `ephemeral = false`, jobs share a VM and can affect each other.

## What the control plane can do

| Function App | Reachable from the internet | Rights |
| --- | --- | --- |
| Webhook | Yes. It rejects requests without a valid signature. | Read the webhook secret, send to the two queues |
| Control plane | No HTTP functions | Read the App's private key, use the queues, manage VMs in the runners' resource group, join the subnet |

If you use them, the control plane also gets read access to `image_access`, and
the right to assign `runner_identities`.

## Secrets

The App's private key and the webhook secret are in Key Vault. Terraform sends
them as write-only values, so they aren't in its state.

To change one:

1. Set the new value in your Terraform variables.
2. Increase `github_app.secrets_version`. Without this, Terraform doesn't notice
   the change.
3. Run `terraform apply`.
4. For a new webhook secret, also change it in the App's settings.

The registration that a VM gets works for one job. The VM deletes its readable
copies on first boot, before the job starts.
