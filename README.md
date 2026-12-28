# GitHub Runners on Azure

**[Documentation](https://zollo.github.io/azure-github-runners/)**

Terraform module for self-hosted GitHub Actions runners on Azure VMs that scale
with your jobs, down to zero. It is the Azure counterpart of
[terraform-aws-github-runner](https://github.com/github-aws-runners/terraform-aws-github-runner),
with a control plane in Python.

> **Status:** covered by unit tests and mocked Terraform tests, but not yet
> deployed to a real subscription.

## How it works

```mermaid
flowchart LR
    GH[GitHub App] -->|workflow_job| WH[Webhook<br>Function App]
    WH -->|queued| SU[(scale-up queue)]
    WH -->|completed| TQ[(terminate queue)]
    SU --> CP[Control plane<br>Function App]
    TQ --> CP
    T([Timers]) -->|scale down, pools| CP
    CP -->|register runner| API[GitHub API]
    CP -->|create, delete| VM[Runner VMs<br>own resource group]
    VM -->|take one job| API
```

1. GitHub reports a queued job. The webhook checks the signature, finds a
   runner configuration with the job's labels, and queues the job.
2. The control plane registers a single-use runner with GitHub and creates a VM
   for it. It tries your VM sizes and zones in order, Spot before regular VMs.
3. The VM installs the runner, runs one job, and powers off.
4. GitHub reports the completed job, and the control plane deletes the VM.
   Every five minutes it also removes VMs that are idle, broken or left over.

## Quick start

You need Terraform 1.11+, Python 3 with pip, a signed-in
[Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli), and the
right to assign roles (Owner, or Contributor with User Access Administrator).

1. [Create a GitHub App](https://github.com/settings/apps/new) with the webhook
   turned off for now.
   - Repository permissions: **Actions** read-only, and **Administration**
     read and write.
   - For organization runners, instead of Administration: the organization
     permission **Self-hosted runners** read and write.
   - Generate a private key, and install the App on your repositories.
2. Deploy the [default example](examples/default):

   ```sh
   python scripts/build_functions.py
   cd examples/default
   cp terraform.tfvars.example terraform.tfvars   # fill in your values
   export TF_VAR_webhook_secret=$(openssl rand -hex 32)
   terraform init && terraform apply
   terraform output webhook_url
   ```

3. In the App's settings, turn on the webhook with that URL and secret, and
   **subscribe to the "Workflow job" event**.
4. Use it: `runs-on: [self-hosted, linux, x64]`.

The [multi-runner example](examples/multi-runner) has two kinds of runners, a
pool during office hours, and a NAT gateway. The
[reference](https://zollo.github.io/azure-github-runners/reference/) describes all
settings.

## Security

- **Public repositories:** a pull request from a fork can change `runs-on` and
  run its code on your runners. Under Settings > Actions > General, require
  approval for all external contributors. Nothing in this module replaces that.
- Runner VMs have no Azure identity unless you give them one, accept no inbound
  connections, and are used for one job by default.
- The public webhook app can only read its own secret and send to the queues.
  The app that manages VMs has no HTTP functions, and rights only on the
  runners' resource group and subnet.
- The GitHub App's secrets are in Key Vault, and not in the Terraform state.
- With `ephemeral = false`, jobs share a VM and can affect each other.

## Not included

Compared to the AWS module: Windows runners, macOS runners (Azure has no Mac
VMs), several GitHub Apps for more API quota, choosing a VM size through job
labels, and shipping logs from the runner VMs.

## Development

```sh
pip install -r functions/requirements-dev.txt
(cd functions && ruff check . && ruff format --check . && pytest)
terraform init && terraform test
```

The documentation is in [docs](docs), built with [Retype](https://retype.com).
Changed inputs and outputs also go in `docs/reference.md`, which CI checks:

```sh
python scripts/check_docs.py
npm install --global retypeapp@4.6.0
retype start docs --pro
```
