# Two kinds of runners behind one GitHub App: small x64 ones with a pool during
# office hours, and larger Arm ones. They share a NAT gateway, so all traffic
# leaves from one fixed address.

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
  name     = "ghr-multi"
  location = var.location
}

resource "azurerm_virtual_network" "this" {
  name                = "ghr-multi"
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

resource "azurerm_public_ip" "nat" {
  name                = "ghr-multi-nat"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  allocation_method   = "Static"
  sku                 = "Standard"
}

resource "azurerm_nat_gateway" "this" {
  name                = "ghr-multi"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  sku_name            = "Standard"
}

resource "azurerm_nat_gateway_public_ip_association" "this" {
  nat_gateway_id       = azurerm_nat_gateway.this.id
  public_ip_address_id = azurerm_public_ip.nat.id
}

resource "azurerm_subnet_nat_gateway_association" "this" {
  subnet_id      = azurerm_subnet.runners.id
  nat_gateway_id = azurerm_nat_gateway.this.id
}

module "runners" {
  source = "../../"

  prefix              = "ghr-multi"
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
    # runs-on: [self-hosted, linux, x64]
    linux-x64 = {
      vm_sizes      = ["Standard_D2as_v5", "Standard_D2s_v5"]
      maximum_count = 10

      pool = {
        owner = var.repository_allow_list[0]
        schedules = [
          { cron = "0 8 * * 1-5", size = 2, timezone = "America/New_York" },
          { cron = "0 18 * * 1-5", size = 0, timezone = "America/New_York" },
        ]
      }
    }

    # runs-on: [self-hosted, linux, arm64, large]
    linux-arm64-large = {
      architecture       = "arm64"
      extra_labels       = ["large"]
      exact_label_match  = true
      vm_sizes           = ["Standard_D8ps_v6", "Standard_D8ps_v5"]
      on_demand_failover = false
      os_disk            = { size_gb = 128, storage_type = "Premium_LRS" }
    }
  }

  # Jobs have no business on the private network.
  runner_security_rules = {
    deny-private-networks = {
      priority                     = 200
      access                       = "Deny"
      destination_address_prefixes = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]
    }
  }
}

output "webhook_url" {
  value = module.runners.webhook_url
}

output "runner_labels" {
  value = module.runners.runner_labels
}
