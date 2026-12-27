variable "prefix" {
  description = "Prefix for all resource and runner names. Use a different one for each deployment."
  type        = string
  default     = "ghr"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{0,14}[a-z0-9]$", var.prefix))
    error_message = "Use 2 to 16 lowercase letters, digits and hyphens. Start with a letter and don't end with a hyphen."
  }
}

variable "location" {
  description = "Azure region. It must support the Functions Flex Consumption plan, and be the region of the runners' virtual network."
  type        = string
}

variable "resource_group_name" {
  description = "Name of the existing resource group for the control plane."
  type        = string
}

variable "runner_resource_group_name" {
  description = "Name of the resource group that the module creates for the runner VMs. Don't put anything else in it. Defaults to `<prefix>-runners`."
  type        = string
  default     = null
}

variable "subnet_id" {
  description = "Subnet for the runners. New subnets have no outbound internet access of their own: use a NAT gateway or set `public_ip` on the runner configurations."
  type        = string
}

variable "tags" {
  description = "Tags for all resources, including the runner VMs."
  type        = map(string)
  default     = {}
}

variable "github_app" {
  description = <<-EOT
    The GitHub App that the control plane uses.

    - `id`: App ID (or client ID).
    - `private_key`: private key, as PEM or base64-encoded PEM.
    - `webhook_secret`: webhook secret.
    - `secrets_version`: increase it to write a changed key or secret to Key Vault.

    Both secrets go to a Key Vault as write-only values and don't end up in the
    Terraform state.
  EOT
  type = object({
    id              = string
    private_key     = string
    webhook_secret  = string
    secrets_version = optional(number, 1)
  })
  sensitive = true

  validation {
    condition     = length(var.github_app.webhook_secret) >= 16
    error_message = "The webhook secret must have at least 16 characters. It is all that protects the public endpoint."
  }
}

variable "github_url" {
  description = "URL of GitHub. Change it for GitHub Enterprise Server or ghe.com."
  type        = string
  default     = "https://github.com"
}

variable "github_api_url" {
  description = "URL of the GitHub API, such as `https://github.example.com/api/v3` for GitHub Enterprise Server."
  type        = string
  default     = "https://api.github.com"
}

variable "repository_allow_list" {
  description = "Repositories (`owner/name`) whose jobs may start runners. Empty allows every repository where the App is installed."
  type        = list(string)
  default     = []
}

variable "functions_package" {
  description = <<-EOT
    Code for the Function Apps. Set one of:

    - `path`: a local zip, built with `scripts/build_functions.py`. Terraform deploys it with the Azure CLI, which must be signed in.
    - `url`: a zip that Azure can download without signing in, such as an asset of a GitHub release.
  EOT
  type = object({
    path = optional(string)
    url  = optional(string)
  })

  validation {
    condition     = (var.functions_package.path == null) != (var.functions_package.url == null)
    error_message = "Set either path or url."
  }
}

variable "runner_identities" {
  description = "User-assigned identities (name to resource ID) that runner configurations can use through `identities`. Every job on such a runner can act as the identity."
  type        = map(string)
  default     = {}
}

variable "image_access" {
  description = "Custom images or galleries (any name to resource ID) that the control plane needs to read."
  type        = map(string)
  default     = {}
}

variable "runner_configs" {
  description = <<-EOT
    Runner configurations, by name.

    Which jobs:
    - `extra_labels`: added to `self-hosted`, `linux` and the architecture.
    - `disable_default_labels`: use only `extra_labels`.
    - `exact_label_match`: only take jobs that ask for all of the labels. Otherwise a job may ask for some of them.
    - `organization_runners`: register with the organization instead of the repository.
    - `runner_group`: runner group, for organization runners.

    Life cycle:
    - `ephemeral`: use every VM for one job. Recommended.
    - `maximum_count`: most VMs at a time. -1 for no limit.
    - `minimum_running_time_minutes`, `boot_time_minutes`, `maximum_lifetime_minutes`: how long an idle runner stays at least, how long a VM may take to come online, and when a VM is deleted no matter what.
    - `delay_seconds`: wait before starting a VM, so that an idle runner can take the job. Defaults to 0 for ephemeral runners, otherwise 30.
    - `job_retry`: start another VM when the job is still queued after `delay_seconds`, up to `max_attempts` times.
    - `pool`: keep idle runners ready. `owner` is an organization, or `owner/name` for a repository. The `size` of the schedule that fired last applies, until another one fires.

    Virtual machine:
    - `architecture`: `x64` or `arm64`. Has to fit `vm_sizes`.
    - `vm_sizes`: sizes in order of preference. The next one is tried when Azure has no capacity.
    - `zones`: availability zones to try. Empty lets Azure choose.
    - `spot`, `spot_max_price`, `on_demand_failover`: use Spot VMs, the highest hourly price in USD (-1 for the regular price), and whether to use regular VMs when there is no Spot capacity.
    - `image`: marketplace image. Defaults to Ubuntu 24.04. Or `image_id`: a custom image, see `image_access`.
    - `os_disk`: `ephemeral_placement` (`CacheDisk`, `ResourceDisk` or `NvmeDisk`) puts the disk on the host, which is faster and free, but has to fit the size.
    - `public_ip`: give each VM a public IP for outbound access. Inbound traffic stays blocked.
    - `security_type`: such as `TrustedLaunch`.
    - `identities`: names from `runner_identities`.
    - `admin_ssh_public_key`: for debugging. Without it nobody can sign in.

    Software:
    - `install_docker`, `run_as`: install Docker, and the user that runs jobs.
    - `pre_install`, `post_install`: scripts that run as root on first boot.
    - `hook_job_started`, `hook_job_completed`: scripts that run before and after each job.
  EOT
  type = map(object({
    extra_labels           = optional(list(string), [])
    disable_default_labels = optional(bool, false)
    exact_label_match      = optional(bool, false)
    organization_runners   = optional(bool, false)
    runner_group           = optional(string, "Default")

    ephemeral                    = optional(bool, true)
    maximum_count                = optional(number, 3)
    minimum_running_time_minutes = optional(number, 5)
    boot_time_minutes            = optional(number, 10)
    maximum_lifetime_minutes     = optional(number, 7200)
    delay_seconds                = optional(number)
    job_retry = optional(object({
      max_attempts  = optional(number, 2)
      delay_seconds = optional(number, 300)
    }), {})
    pool = optional(object({
      owner = string
      schedules = list(object({
        cron     = string
        size     = number
        timezone = optional(string, "UTC")
      }))
    }))

    architecture       = optional(string, "x64")
    vm_sizes           = list(string)
    zones              = optional(list(string), [])
    spot               = optional(bool, true)
    spot_max_price     = optional(number, -1)
    on_demand_failover = optional(bool, true)
    image = optional(object({
      publisher = string
      offer     = string
      sku       = string
      version   = optional(string, "latest")
    }))
    image_id = optional(string)
    os_disk = optional(object({
      size_gb             = optional(number)
      storage_type        = optional(string, "StandardSSD_LRS")
      ephemeral_placement = optional(string)
    }), {})
    public_ip            = optional(bool, false)
    security_type        = optional(string)
    identities           = optional(list(string), [])
    admin_ssh_public_key = optional(string)
    tags                 = optional(map(string), {})

    install_docker     = optional(bool, true)
    run_as             = optional(string, "runner")
    pre_install        = optional(string, "")
    post_install       = optional(string, "")
    hook_job_started   = optional(string, "")
    hook_job_completed = optional(string, "")
  }))

  validation {
    condition     = length(var.runner_configs) > 0
    error_message = "Add at least one runner configuration."
  }

  validation {
    condition     = alltrue([for name, _ in var.runner_configs : can(regex("^[a-z0-9]([a-z0-9-]{0,28}[a-z0-9])?$", name))])
    error_message = "Names of runner configurations have 1 to 30 lowercase letters, digits and hyphens."
  }

  validation {
    condition     = alltrue([for config in var.runner_configs : contains(["x64", "arm64"], config.architecture)])
    error_message = "The architecture must be x64 or arm64."
  }

  validation {
    condition     = alltrue([for config in var.runner_configs : length(config.vm_sizes) > 0])
    error_message = "Every runner configuration needs at least one VM size."
  }

  validation {
    condition     = alltrue([for config in var.runner_configs : config.image == null || config.image_id == null])
    error_message = "Set either image or image_id."
  }

  validation {
    condition     = alltrue([for config in var.runner_configs : !config.disable_default_labels || length(config.extra_labels) > 0])
    error_message = "With disable_default_labels, extra_labels can't be empty."
  }

  validation {
    condition = alltrue([
      for config in var.runner_configs :
      config.pool == null ? true : length(split("/", config.pool.owner)) == (config.organization_runners ? 1 : 2)
    ])
    error_message = "The pool owner is an organization for organization runners, otherwise a repository as owner/name."
  }

  validation {
    condition = alltrue(flatten([
      for config in var.runner_configs : [
        for name in config.identities : contains(keys(var.runner_identities), name)
      ]
    ]))
    error_message = "Every name in identities must be a key of runner_identities."
  }
}

variable "runner_security_rules" {
  description = "Extra rules for the runners' network security group, by name, such as one that blocks private networks. Inbound traffic is always blocked."
  type = map(object({
    priority                     = number
    direction                    = optional(string, "Outbound")
    access                       = string
    protocol                     = optional(string, "*")
    source_address_prefix        = optional(string, "*")
    destination_address_prefixes = list(string)
    destination_port_ranges      = optional(list(string), ["0-65535"])
  }))
  default = {}
}

variable "scale_down_schedule" {
  description = "When to look for idle, finished and broken runners, as a six-field NCRONTAB expression."
  type        = string
  default     = "0 */5 * * * *"
}

variable "pool_schedule" {
  description = "When to fill up the pools, as a six-field NCRONTAB expression."
  type        = string
  default     = "30 */5 * * * *"
}

variable "idle_confirmation_seconds" {
  description = "How long a runner has to look idle or lost before its VM is deleted. GitHub's view can be out of date, so keep it just under the scale-down interval or above."
  type        = number
  default     = 240
}

variable "job_retention_seconds" {
  description = "How long to keep trying to start a runner for a job."
  type        = number
  default     = 86400
}

variable "webhook_always_ready_instances" {
  description = "Webhook instances to keep warm. GitHub gives up on a delivery after 10 seconds, so set 1 if cold starts lose jobs. These are billed all the time."
  type        = number
  default     = 0
}

variable "log_retention_days" {
  description = "How long to keep the control plane's logs."
  type        = number
  default     = 30
}
