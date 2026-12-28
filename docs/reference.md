---
label: Reference
icon: list-unordered
order: 40
---

# Reference

Inputs and outputs of the Terraform module. It needs Terraform 1.11 or newer and
the providers `azurerm` 5, `azapi` 2, `random` 3 and `time` 0.12 or newer.

## Required inputs

| Name | Description |
| --- | --- |
| `location` | Azure region. It has to support the Functions Flex Consumption plan, and be the region of the runners' virtual network. |
| `resource_group_name` | Existing resource group for the control plane. |
| `subnet_id` | Subnet for the runners. See [Set up networking](guides/networking.md). |
| `github_app` | The GitHub App. See [below](#github_app). |
| `functions_package` | Code for the Function Apps. See [below](#functions_package). |
| `runner_configs` | Kinds of runners, by name. See [below](#runner_configs). |

### `github_app`

| Attribute | Default | Description |
| --- | --- | --- |
| `id` | required | App ID or client ID. |
| `private_key` | required | Private key, as PEM or base64-encoded PEM. |
| `webhook_secret` | required | Webhook secret, at least 16 characters. |
| `secrets_version` | `1` | Increase it to write a changed key or secret to Key Vault. |

### `functions_package`

Set one of the two.

| Attribute | Default | Description |
| --- | --- | --- |
| `path` | none | Local zip, built with `scripts/build_functions.py`. Terraform deploys it with the Azure CLI, which has to be signed in. |
| `url` | none | Zip that Azure can download without signing in. |

## Optional inputs

| Name | Default | Description |
| --- | --- | --- |
| `prefix` | `"ghr"` | Prefix for resource and runner names, 2 to 16 characters. Use a different one for each deployment. |
| `runner_resource_group_name` | `null` | Resource group that the module creates for the runner VMs. Without a value, it is `<prefix>-runners`. Don't put anything else in it. |
| `tags` | `{}` | Tags for all resources, including the runner VMs. |
| `github_url` | `"https://github.com"` | See [Use GitHub Enterprise](guides/github-enterprise.md). |
| `github_api_url` | `"https://api.github.com"` | See [Use GitHub Enterprise](guides/github-enterprise.md). |
| `repository_allow_list` | `[]` | Repositories (`owner/name`) whose jobs may start runners. Empty allows every repository where the App is installed. |
| `runner_identities` | `{}` | User-assigned identities (name to resource ID) that configurations can use through `identities`. |
| `image_access` | `{}` | Custom images or galleries (any name to resource ID) that the control plane has to read. |
| `runner_security_rules` | `{}` | Extra rules for the runners' network security group. See [below](#runner_security_rules). |
| `scale_down_schedule` | `"0 */5 * * * *"` | When to look for idle, finished and broken runners. Six-field NCRONTAB. |
| `pool_schedule` | `"30 */5 * * * *"` | When to fill up the pools. Six-field NCRONTAB. |
| `idle_confirmation_seconds` | `240` | How long a runner has to look idle or lost before its VM is deleted. Keep it just under the interval of `scale_down_schedule`, or above. |
| `job_retention_seconds` | `86400` | How long to keep trying to start a runner for a job. |
| `webhook_always_ready_instances` | `0` | Webhook instances to keep warm. Set 1 if cold starts lose jobs. These are billed all the time. |
| `log_retention_days` | `30` | How long to keep the control plane's logs. |

## `runner_configs`

A map from a name to its settings. Names have 1 to 30 lowercase letters, digits
and hyphens. Only `vm_sizes` is required.

### Which jobs

See [Choose which jobs run where](guides/labels.md).

| Attribute | Default | Description |
| --- | --- | --- |
| `extra_labels` | `[]` | Labels in addition to `self-hosted`, `linux` and the architecture. |
| `disable_default_labels` | `false` | Use only `extra_labels`. |
| `exact_label_match` | `false` | Only take jobs that ask for all of the labels. |
| `organization_runners` | `false` | Register with the organization instead of the repository. |
| `runner_group` | `"Default"` | Runner group, for organization runners. |

### Life cycle

| Attribute | Default | Description |
| --- | --- | --- |
| `ephemeral` | `true` | Use every VM for one job. |
| `maximum_count` | `3` | Most VMs at a time. -1 for no limit. |
| `minimum_running_time_minutes` | `5` | How long an idle runner stays at least. |
| `boot_time_minutes` | `10` | How long a VM may take to come online. |
| `maximum_lifetime_minutes` | `7200` | When a VM is deleted no matter what. |
| `delay_seconds` | `null` | Wait before starting a VM, so that an idle runner can take the job. Without a value, it is 0 for ephemeral runners and 30 for others. |
| `job_retry` | `{}` | `max_attempts` (2): how many more VMs to start for a job that is still queued. `delay_seconds` (300): how long to wait each time. |
| `pool` | `null` | `owner` and `schedules`, each with `cron`, `size` and `timezone` (UTC). See [Keep runners ready](guides/pools.md). |

### Virtual machine

See [Pick VM sizes and Spot](guides/virtual-machines.md).

| Attribute | Default | Description |
| --- | --- | --- |
| `vm_sizes` | required | Sizes in order of preference. |
| `architecture` | `"x64"` | `x64` or `arm64`. Has to fit `vm_sizes`. |
| `zones` | `[]` | Availability zones to try. Empty lets Azure choose. |
| `spot` | `true` | Use Spot VMs. |
| `spot_max_price` | `-1` | Highest hourly price in USD. -1 allows up to the regular price. |
| `on_demand_failover` | `true` | Use regular VMs when there is no Spot capacity. |
| `image` | `null` | Marketplace image: `publisher`, `offer`, `sku` and `version` (latest). Without a value, it is Ubuntu 24.04. |
| `image_id` | `null` | Custom image, instead of `image`. See [Use your own image](guides/software.md#use-your-own-image). |
| `os_disk` | `{}` | `size_gb`, `storage_type` (StandardSSD_LRS), and `ephemeral_placement`: `CacheDisk`, `ResourceDisk` or `NvmeDisk`. |
| `public_ip` | `false` | Give each VM a public IP for outbound access. |
| `security_type` | `null` | Such as `TrustedLaunch`. |
| `identities` | `[]` | Names from `runner_identities`. Every job can act as them. |
| `admin_ssh_public_key` | `null` | Public key for the user `ghradmin`. |
| `tags` | `{}` | Tags for these VMs. |

### Software

See [Customize the software](guides/software.md).

| Attribute | Default | Description |
| --- | --- | --- |
| `install_docker` | `true` | Install Docker. |
| `run_as` | `"runner"` | User that runs the jobs. |
| `pre_install` | `""` | Script that runs as root before anything is installed. |
| `post_install` | `""` | Script that runs as root before the runner starts. |
| `hook_job_started` | `""` | Script that runs before each job. |
| `hook_job_completed` | `""` | Script that runs after each job. |

## `runner_security_rules`

A map from a rule's name to its settings. Inbound traffic is always blocked.

| Attribute | Default | Description |
| --- | --- | --- |
| `priority` | required | Lower numbers win. |
| `access` | required | `Allow` or `Deny`. |
| `destination_address_prefixes` | required | Address ranges. |
| `direction` | `"Outbound"` | `Outbound` or `Inbound`. |
| `protocol` | `"*"` | Such as `Tcp`. |
| `source_address_prefix` | `"*"` | Address range. |
| `destination_port_ranges` | `["0-65535"]` | Ports. |

## Outputs

| Name | Description |
| --- | --- |
| `webhook_url` | Webhook URL for the GitHub App. |
| `runner_labels` | Labels of each runner configuration. |
| `runner_resource_group_name` | Resource group of the runner VMs. |
| `function_app_names` | Names of the Function Apps: `webhook` and `control_plane`. |
| `application_insights_id` | Application Insights with the control plane's logs. |
| `control_plane_principal_id` | Principal ID of the identity that manages the VMs. |
