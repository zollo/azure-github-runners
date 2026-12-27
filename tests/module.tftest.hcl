# Plans and applies the module against mocked providers. No Azure needed.

mock_provider "azapi" {
  mock_resource "azapi_resource" {
    defaults = {
      id     = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ghr/providers/Microsoft.Web/sites/app"
      output = { hostname = "app.azurewebsites.net" }
    }
  }
}

mock_provider "azurerm" {
  mock_data "azurerm_client_config" {
    defaults = {
      subscription_id = "00000000-0000-0000-0000-000000000000"
      tenant_id       = "00000000-0000-0000-0000-000000000001"
      object_id       = "00000000-0000-0000-0000-000000000002"
    }
  }
  mock_data "azurerm_resource_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ghr"
    }
  }
  mock_resource "azurerm_resource_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ghr-runners"
    }
  }
  mock_resource "azurerm_storage_account" {
    defaults = {
      id                    = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ghr/providers/Microsoft.Storage/storageAccounts/storage"
      primary_blob_endpoint = "https://storage.blob.core.windows.net/"
    }
  }
  mock_resource "azurerm_service_plan" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ghr/providers/Microsoft.Web/serverFarms/plan"
    }
  }
  mock_resource "azurerm_user_assigned_identity" {
    defaults = {
      id           = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ghr/providers/Microsoft.ManagedIdentity/userAssignedIdentities/identity"
      client_id    = "00000000-0000-0000-0000-000000000003"
      principal_id = "00000000-0000-0000-0000-000000000004"
    }
  }
  mock_resource "azurerm_network_security_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ghr-runners/providers/Microsoft.Network/networkSecurityGroups/nsg"
    }
  }
  mock_resource "azurerm_key_vault" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ghr/providers/Microsoft.KeyVault/vaults/vault"
    }
  }
  mock_resource "azurerm_key_vault_secret" {
    defaults = {
      resource_versionless_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ghr/providers/Microsoft.KeyVault/vaults/vault/secrets/secret"
      versionless_id          = "https://vault.vault.azure.net/secrets/secret"
    }
  }
  mock_resource "azurerm_servicebus_namespace" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ghr/providers/Microsoft.ServiceBus/namespaces/sb"
    }
  }
  mock_resource "azurerm_servicebus_queue" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ghr/providers/Microsoft.ServiceBus/namespaces/sb/queues/queue"
    }
  }
  mock_resource "azurerm_log_analytics_workspace" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ghr/providers/Microsoft.OperationalInsights/workspaces/logs"
    }
  }
  mock_resource "azurerm_role_definition" {
    defaults = {
      role_definition_resource_id = "/subscriptions/00000000-0000-0000-0000-000000000000/providers/Microsoft.Authorization/roleDefinitions/00000000-0000-0000-0000-000000000005"
    }
  }
}

mock_provider "time" {}

variables {
  location            = "eastus2"
  resource_group_name = "ghr"
  subnet_id           = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/network/providers/Microsoft.Network/virtualNetworks/vnet/subnets/runners"
  functions_package   = { url = "https://example.com/functions.zip" }
  github_app = {
    id             = "1"
    private_key    = "key"
    webhook_secret = "0123456789abcdef"
  }
  runner_configs = {
    linux = { vm_sizes = ["Standard_D2s_v5"] }
  }
}

run "defaults" {
  assert {
    condition     = output.webhook_url == "https://app.azurewebsites.net/webhook"
    error_message = "Unexpected webhook URL"
  }
  assert {
    condition     = output.runner_labels.linux == tolist(["self-hosted", "linux", "x64"])
    error_message = "Unexpected default labels"
  }
  assert {
    condition     = local.runner_configs.linux.ephemeral && local.runner_configs.linux.delay_seconds == 0
    error_message = "Runners must be ephemeral, and start without delay"
  }
  assert {
    condition     = azurerm_role_definition.subnet.scope == "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/network"
    error_message = "The subnet role belongs to the subnet's resource group"
  }
  assert {
    condition     = azurerm_servicebus_queue.scale_up.requires_session
    error_message = "Sessions enforce the maximum count"
  }
}

run "options" {
  command = plan

  variables {
    runner_identities = { deploy = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/x/providers/Microsoft.ManagedIdentity/userAssignedIdentities/deploy" }
    runner_configs = {
      arm = {
        architecture = "arm64"
        vm_sizes     = ["Standard_D2ps_v6"]
        ephemeral    = false
        extra_labels = ["big", "linux"]
        identities   = ["deploy"]
      }
      custom = {
        vm_sizes               = ["Standard_D2s_v5"]
        image_id               = "/image"
        disable_default_labels = true
        extra_labels           = ["custom"]
        pool = {
          owner     = "zollo/app"
          schedules = [{ cron = "0 8 * * *", size = 1 }]
        }
      }
    }
  }

  assert {
    condition     = output.runner_labels.arm == tolist(["self-hosted", "linux", "arm64", "big"])
    error_message = "Labels must be unique and keep their order"
  }
  assert {
    condition     = local.runner_configs.arm.image.sku == "server-arm64" && local.runner_configs.arm.delay_seconds == 30
    error_message = "Unexpected defaults for a persistent Arm runner"
  }
  assert {
    condition     = local.runner_configs.custom.image == tomap({ id = "/image" })
    error_message = "A custom image must replace the marketplace image"
  }
  assert {
    condition     = output.runner_labels.custom == tolist(["custom"])
    error_message = "Default labels must be off"
  }
}

run "rejects_bad_configurations" {
  command = plan

  variables {
    runner_configs = {
      Linux = { vm_sizes = [], architecture = "x86", identities = ["missing"] }
    }
  }

  expect_failures = [var.runner_configs]
}

run "rejects_a_pool_owner_of_the_wrong_kind" {
  command = plan

  variables {
    runner_configs = {
      linux = {
        vm_sizes = ["Standard_D2s_v5"]
        pool     = { owner = "zollo", schedules = [] }
      }
    }
  }

  expect_failures = [var.runner_configs]
}

run "rejects_two_packages" {
  command = plan

  variables {
    functions_package = { url = "https://example.com/functions.zip", path = "functions.zip" }
  }

  expect_failures = [var.functions_package]
}
