data "azurerm_client_config" "current" {}

data "azurerm_resource_group" "control_plane" {
  name = var.resource_group_name
}

resource "random_string" "suffix" {
  length  = 6
  special = false
  upper   = false
}

locals {
  name   = "${var.prefix}-${random_string.suffix.result}"
  tags   = merge({ "ghr:environment" = var.prefix }, var.tags)
  group  = data.azurerm_resource_group.control_plane
  queues = { scale_up = "scale-up", terminate = "terminate" }

  labels = {
    for name, config in var.runner_configs : name => distinct(concat(
      config.disable_default_labels ? [] : ["self-hosted", "linux", config.architecture],
      config.extra_labels,
    ))
  }

  # What the control plane reads. The names are those of RunnerConfig in
  # functions/ghrunners/config.py.
  runner_configs = {
    for name, config in var.runner_configs : name => {
      name                         = name
      labels                       = local.labels[name]
      exact_label_match            = config.exact_label_match
      organization_runners         = config.organization_runners
      ephemeral                    = config.ephemeral
      runner_group                 = config.runner_group
      maximum_count                = config.maximum_count
      delay_seconds                = coalesce(config.delay_seconds, config.ephemeral ? 0 : 30)
      job_retry_max_attempts       = config.job_retry.max_attempts
      job_retry_delay_seconds      = config.job_retry.delay_seconds
      boot_time_minutes            = config.boot_time_minutes
      minimum_running_time_minutes = config.minimum_running_time_minutes
      maximum_lifetime_minutes     = config.maximum_lifetime_minutes
      pool                         = config.pool

      location           = var.location
      architecture       = config.architecture
      vm_sizes           = config.vm_sizes
      zones              = config.zones
      spot               = config.spot
      spot_max_price     = config.spot_max_price
      on_demand_failover = config.on_demand_failover
      image = config.image_id != null ? { for key, value in { id = config.image_id } : key => value } : {
        for key, value in coalesce(config.image, {
          publisher = "Canonical"
          offer     = "ubuntu-24_04-lts"
          sku       = config.architecture == "arm64" ? "server-arm64" : "server"
          version   = "latest"
        }) : key => value
      }
      os_disk                   = config.os_disk
      subnet_id                 = var.subnet_id
      network_security_group_id = azurerm_network_security_group.runners.id
      public_ip                 = config.public_ip
      security_type             = config.security_type
      identity_ids              = [for identity in config.identities : var.runner_identities[identity]]
      admin_ssh_public_key      = config.admin_ssh_public_key
      tags                      = merge(var.tags, config.tags)

      install_docker     = config.install_docker
      run_as             = config.run_as
      pre_install        = config.pre_install
      post_install       = config.post_install
      hook_job_started   = config.hook_job_started
      hook_job_completed = config.hook_job_completed
    }
  }

  # The webhook only has to match labels.
  webhook_configs = {
    for name, config in local.runner_configs : name => {
      name                 = name
      labels               = config.labels
      exact_label_match    = config.exact_label_match
      organization_runners = config.organization_runners
      delay_seconds        = config.delay_seconds
    }
  }

  common_settings = {
    PREFIX                              = var.prefix
    SCALE_UP_QUEUE                      = local.queues.scale_up
    TERMINATE_QUEUE                     = local.queues.terminate
    ServiceBus__fullyQualifiedNamespace = "${azurerm_servicebus_namespace.this.name}.servicebus.windows.net"
    ServiceBus__credential              = "managedidentity"
  }
}

# -- Control plane: webhook ---------------------------------------------------

resource "azurerm_user_assigned_identity" "webhook" {
  name                = "${local.name}-webhook"
  resource_group_name = local.group.name
  location            = var.location
  tags                = local.tags
}

module "webhook" {
  source = "./modules/function-app"

  name                 = "${local.name}-webhook"
  storage_account_name = "${substr(replace(var.prefix, "-", ""), 0, 12)}wh${random_string.suffix.result}"
  resource_group       = { id = local.group.id, name = local.group.name }
  location             = var.location
  tags                 = local.tags
  identity = {
    id           = azurerm_user_assigned_identity.webhook.id
    client_id    = azurerm_user_assigned_identity.webhook.client_id
    principal_id = azurerm_user_assigned_identity.webhook.principal_id
  }

  package                                = var.functions_package
  application_insights_connection_string = azurerm_application_insights.this.connection_string
  always_ready                           = var.webhook_always_ready_instances > 0 ? { http = var.webhook_always_ready_instances } : {}

  app_settings = merge(
    local.common_settings,
    {
      APP_ROLE              = "webhook"
      ServiceBus__clientId  = azurerm_user_assigned_identity.webhook.client_id
      WEBHOOK_SECRET_URI    = azurerm_key_vault_secret.github_app["webhook-secret"].versionless_id
      REPOSITORY_ALLOW_LIST = jsonencode(var.repository_allow_list)
    },
    {
      for index, name in sort(keys(local.webhook_configs)) :
      "RUNNER_CONFIG_${index}" => base64gzip(jsonencode(local.webhook_configs[name]))
    },
  )

  depends_on = [
    azurerm_role_assignment.webhook_queue,
    azurerm_role_assignment.webhook_secret,
  ]
}

# -- Control plane: scaling ---------------------------------------------------

resource "azurerm_user_assigned_identity" "control_plane" {
  name                = "${local.name}-control-plane"
  resource_group_name = local.group.name
  location            = var.location
  tags                = local.tags
}

module "control_plane" {
  source = "./modules/function-app"

  name                 = "${local.name}-control"
  storage_account_name = "${substr(replace(var.prefix, "-", ""), 0, 12)}cp${random_string.suffix.result}"
  resource_group       = { id = local.group.id, name = local.group.name }
  location             = var.location
  tags                 = local.tags
  identity = {
    id           = azurerm_user_assigned_identity.control_plane.id
    client_id    = azurerm_user_assigned_identity.control_plane.client_id
    principal_id = azurerm_user_assigned_identity.control_plane.principal_id
  }

  package                                = var.functions_package
  application_insights_connection_string = azurerm_application_insights.this.connection_string
  instance_memory_mb                     = 2048

  app_settings = merge(
    local.common_settings,
    {
      APP_ROLE                  = "control-plane"
      ServiceBus__clientId      = azurerm_user_assigned_identity.control_plane.client_id
      GITHUB_APP_ID             = nonsensitive(var.github_app.id)
      GITHUB_APP_KEY_URI        = azurerm_key_vault_secret.github_app["private-key"].versionless_id
      GITHUB_URL                = var.github_url
      GITHUB_API_URL            = var.github_api_url
      RUNNER_SUBSCRIPTION_ID    = data.azurerm_client_config.current.subscription_id
      RUNNER_RESOURCE_GROUP     = azurerm_resource_group.runners.name
      SCALE_DOWN_SCHEDULE       = var.scale_down_schedule
      POOL_SCHEDULE             = var.pool_schedule
      IDLE_CONFIRMATION_SECONDS = tostring(var.idle_confirmation_seconds)
      JOB_RETENTION_SECONDS     = tostring(var.job_retention_seconds)
    },
    {
      for index, name in sort(keys(local.runner_configs)) :
      "RUNNER_CONFIG_${index}" => base64gzip(jsonencode(local.runner_configs[name]))
    },
  )

  depends_on = [
    azurerm_role_assignment.control_plane_queue,
    azurerm_role_assignment.control_plane_secret,
    azurerm_role_assignment.control_plane_runners,
    azurerm_role_assignment.control_plane_subnet,
  ]
}
