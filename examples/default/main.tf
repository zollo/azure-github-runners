# Ephemeral Spot runners for the repositories where the GitHub App is installed.
# While no jobs run, the main cost is the base price of Service Bus Standard,
# about 10 USD a month.

terraform {
  required_version = ">= 1.11"

  required_providers {
    azapi = {
      source  = "Azure/azapi"
      version = "~> 2.0"
    }
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.0"
    }
  }
}

provider "azapi" {
  subscription_id = var.subscription_id
}

provider "azurerm" {
  subscription_id     = var.subscription_id
  storage_use_azuread = true

  features {}
}

resource "azurerm_resource_group" "this" {
  name     = "ghr"
  location = var.location
}

resource "azurerm_virtual_network" "this" {
  name                = "ghr"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  address_space       = ["10.90.0.0/24"]
}

resource "azurerm_subnet" "runners" {
  name                 = "runners"
  resource_group_name  = azurerm_resource_group.this.name
  virtual_network_name = azurerm_virtual_network.this.name
  address_prefixes     = ["10.90.0.0/25"]
}

module "runners" {
  source = "../../"

  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  subnet_id           = azurerm_subnet.runners.id

  github_app = {
    id             = var.github_app_id
    private_key    = file(var.github_app_private_key_file)
    webhook_secret = var.webhook_secret
  }
  repository_allow_list = var.repository_allow_list

  functions_package = { path = "${path.module}/../../dist/functions.zip" }

  runner_configs = {
    linux = {
      # Several sizes give Azure more places to find Spot capacity.
      vm_sizes = ["Standard_D2as_v5", "Standard_D2s_v5", "Standard_D2ads_v5"]
      # Cheaper than a NAT gateway, as the address exists only while the VM does.
      public_ip     = true
      maximum_count = 4
    }
  }
}

output "webhook_url" {
  value = module.runners.webhook_url
}

output "runner_labels" {
  value = module.runners.runner_labels
}
