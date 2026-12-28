---
label: Get started
icon: rocket
order: 90
---

# Get started

This deploys the [default example](https://github.com/zollo/azure-github-runners/tree/main/examples/default):
Spot runners for x64 Linux jobs, at most four at a time, in a new resource group
and virtual network.

## Before you start

You need:

- Terraform 1.11 or newer
- Python 3 with pip
- The [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli),
  signed in with `az login`
- An Azure subscription where you can assign roles: Owner, or Contributor
  together with User Access Administrator
- A region that supports the Functions Flex Consumption plan. List them with
  `az functionapp list-flexconsumption-locations`. The example uses `eastus2`.
- Enough quota in that region for the VM sizes, including Spot cores

!!!danger Public repositories
A pull request from a fork can run its code on your runners. Before you
install the App on a public repository, read
[Public repositories](security.md#public-repositories).
!!!

## 1. Create a GitHub App

[Create a GitHub App](https://github.com/settings/apps/new). Clear **Active**
under Webhook for now, as you don't have the URL yet.

Give it these permissions:

| Runners for | Permission | Access |
| --- | --- | --- |
| Both | Repository: Actions | Read-only |
| Repositories | Repository: Administration | Read and write |
| An organization | Organization: Self-hosted runners | Read and write |

The default example registers runners with repositories. For organization
runners, also set `organization_runners = true` in the runner configuration.

Then:

1. Note the **App ID**.
2. Generate a private key and save the `.pem` file.
3. Install the App on the repositories that should use the runners.

## 2. Deploy

```sh
git clone https://github.com/zollo/azure-github-runners.git
cd azure-github-runners
python scripts/build_functions.py

cd examples/default
cp terraform.tfvars.example terraform.tfvars
```

Fill in `terraform.tfvars`:

```hcl
subscription_id             = "00000000-0000-0000-0000-000000000000"
github_app_id               = "123456"
github_app_private_key_file = "github-app.pem"
repository_allow_list       = ["owner/repository"]
```

Create a webhook secret and deploy:

```sh
export TF_VAR_webhook_secret=$(openssl rand -hex 32)
terraform init
terraform apply
```

Keep the secret. You need it in the next step, and every time you run Terraform.

## 3. Turn on the webhook

In the App's settings:

1. Under Webhook, select **Active**.
2. Set the URL to the output of `terraform output -raw webhook_url`.
3. Set the secret to the value of `TF_VAR_webhook_secret`.
4. Under Permissions & events, subscribe to the **Workflow job** event.

Then open **Advanced**, **Recent deliveries**. The `ping` delivery should have
status 200. If it doesn't, see [Troubleshooting](operations.md#troubleshooting).

## 4. Run a job

Add this workflow to one of the repositories, and start it from the Actions tab:

```yaml .github/workflows/runner-test.yml
name: Runner test
on: workflow_dispatch

jobs:
  hello:
    runs-on: [self-hosted, linux, x64]
    steps:
      - run: echo "Running on $(hostname)"
```

While it runs, you can watch the VM come and go:

```sh
az vm list --resource-group ghr-runners --output table
```

## Check the deployment

- [ ] One Function App lists the function `webhook`. The other lists
      `scale_up`, `terminate`, `scale_down` and `pool`.
- [ ] The test job ran, and its VM is gone afterwards.
- [ ] With more jobs than `maximum_count`, the extra ones wait and then run.
- [ ] When no jobs run, only the network security group is left in the
      `ghr-runners` resource group.

## Use it in your own Terraform

The example's folder is a good template. The part that matters:

```hcl
module "runners" {
  source = "./azure-github-runners" # your clone of the repository

  location            = "eastus2"
  resource_group_name = "github-runners"
  subnet_id           = azurerm_subnet.runners.id

  github_app = {
    id             = var.github_app_id
    private_key    = file("github-app.pem")
    webhook_secret = var.webhook_secret
  }
  repository_allow_list = ["owner/repository"]

  functions_package = {
    path = "./azure-github-runners/dist/functions.zip"
  }

  runner_configs = {
    linux = {
      vm_sizes  = ["Standard_D2as_v5", "Standard_D2s_v5"]
      public_ip = true
    }
  }
}
```

Your configuration also needs `azurerm` and `azapi` provider blocks. Set
`storage_use_azuread = true` on `azurerm`, because the module turns off storage
account keys. The resource group has to exist already.

## Remove it

1. Turn off the webhook in the App's settings, so that no new VMs start.
2. Wait until `az vm list --resource-group ghr-runners` is empty. Terraform
   doesn't know about the runner VMs, so it can't delete them.
3. Run `terraform destroy`.
