resource "azurerm_storage_account" "this" {
  name                = var.storage_account_name
  resource_group_name = var.resource_group.name
  location            = var.location

  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  shared_access_key_enabled       = false
  allow_nested_items_to_be_public = false

  tags = var.tags
}

resource "azurerm_storage_container" "package" {
  name               = "package"
  storage_account_id = azurerm_storage_account.this.id
}

# The Functions host keeps locks, keys and timer state in its storage account.
resource "azurerm_role_assignment" "storage" {
  for_each = toset([
    "Storage Blob Data Owner",
    "Storage Queue Data Contributor",
    "Storage Table Data Contributor",
  ])

  scope                = azurerm_storage_account.this.id
  role_definition_name = each.key
  principal_id         = var.identity.principal_id
  principal_type       = "ServicePrincipal"
}

# New role assignments take a while to work everywhere.
resource "time_sleep" "role_propagation" {
  create_duration = "60s"
  triggers = {
    assignments = join(",", [for assignment in azurerm_role_assignment.storage : assignment.id])
  }
}

resource "azurerm_service_plan" "this" {
  name                = var.name
  resource_group_name = var.resource_group.name
  location            = var.location
  os_type             = "Linux"
  sku_name            = "FC1"
  tags                = var.tags
}

locals {
  app_settings = merge(var.app_settings, {
    APPLICATIONINSIGHTS_CONNECTION_STRING = var.application_insights_connection_string
    AZURE_CLIENT_ID                       = var.identity.client_id
    AzureWebJobsStorage__accountName      = azurerm_storage_account.this.name
    AzureWebJobsStorage__clientId         = var.identity.client_id
    AzureWebJobsStorage__credential       = "managedidentity"
  })
}

# Not azurerm_function_app_flex_consumption: that resource always adds an
# AzureWebJobsStorage setting with an empty key, which breaks identity-based
# storage and stops queue triggers from scaling.
# https://github.com/hashicorp/terraform-provider-azurerm/issues/29149
resource "azapi_resource" "this" {
  type      = "Microsoft.Web/sites@2024-04-01"
  name      = var.name
  parent_id = var.resource_group.id
  location  = var.location
  tags      = var.tags

  # The system-assigned identity has no rights. The platform has been unreliable
  # for apps that only have a user-assigned one.
  # https://github.com/Azure/azure-functions-host/issues/10904
  identity {
    type         = "SystemAssigned, UserAssigned"
    identity_ids = [var.identity.id]
  }

  body = {
    kind = "functionapp,linux"
    properties = {
      serverFarmId = azurerm_service_plan.this.id
      httpsOnly    = true
      functionAppConfig = {
        deployment = {
          storage = {
            type  = "blobContainer"
            value = "${azurerm_storage_account.this.primary_blob_endpoint}${azurerm_storage_container.package.name}"
            authentication = {
              type                           = "UserAssignedIdentity"
              userAssignedIdentityResourceId = var.identity.id
            }
          }
        }
        runtime = {
          name    = "python"
          version = "3.13"
        }
        scaleAndConcurrency = {
          instanceMemoryMB     = var.instance_memory_mb
          maximumInstanceCount = var.maximum_instance_count
          alwaysReady = [
            for name, count in var.always_ready : { name = name, instanceCount = count }
          ]
        }
      }
      siteConfig = {
        minTlsVersion = "1.2"
        appSettings   = [for name, value in local.app_settings : { name = name, value = value }]
      }
    }
  }

  response_export_values = {
    hostname = "properties.defaultHostName"
  }

  depends_on = [time_sleep.role_propagation]
}

resource "azapi_resource_action" "package_url" {
  count = var.package.url == null ? 0 : 1

  type        = "Microsoft.Web/sites/extensions@2022-09-01"
  resource_id = "${azapi_resource.this.id}/extensions/onedeploy"
  method      = "PUT"
  body = {
    properties = {
      packageUri  = var.package.url
      remoteBuild = false
    }
  }
}

resource "terraform_data" "package_path" {
  count = var.package.path == null ? 0 : 1

  triggers_replace = {
    app     = azapi_resource.this.id
    package = filesha256(var.package.path)
  }

  provisioner "local-exec" {
    command = join(" ", [
      "az functionapp deployment source config-zip",
      "--subscription", provider::azurerm::parse_resource_id(azapi_resource.this.id).subscription_id,
      "--resource-group", var.resource_group.name,
      "--name", var.name,
      "--src", "\"${abspath(var.package.path)}\"",
      "--build-remote false",
    ])
  }
}
