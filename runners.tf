# Runner VMs live in a resource group of their own. That keeps the control
# plane's rights away from everything else.
resource "azurerm_resource_group" "runners" {
  name     = coalesce(var.runner_resource_group_name, "${var.prefix}-runners")
  location = var.location
  tags     = local.tags
}

resource "azurerm_network_security_group" "runners" {
  name                = "${local.name}-runners"
  resource_group_name = azurerm_resource_group.runners.name
  location            = var.location
  tags                = local.tags
}

# Azure's default rules allow traffic from the whole virtual network. Runners
# only make outbound connections, so block all of it.
resource "azurerm_network_security_rule" "deny_inbound" {
  name                        = "deny-all-inbound"
  resource_group_name         = azurerm_resource_group.runners.name
  network_security_group_name = azurerm_network_security_group.runners.name
  priority                    = 100
  direction                   = "Inbound"
  access                      = "Deny"
  protocol                    = "*"
  source_address_prefix       = "*"
  source_port_range           = "*"
  destination_address_prefix  = "*"
  destination_port_range      = "*"
}

resource "azurerm_network_security_rule" "custom" {
  for_each = var.runner_security_rules

  name                         = each.key
  resource_group_name          = azurerm_resource_group.runners.name
  network_security_group_name  = azurerm_network_security_group.runners.name
  priority                     = each.value.priority
  direction                    = each.value.direction
  access                       = each.value.access
  protocol                     = each.value.protocol
  source_address_prefix        = each.value.source_address_prefix
  source_port_range            = "*"
  destination_address_prefixes = each.value.destination_address_prefixes
  destination_port_ranges      = each.value.destination_port_ranges
}

resource "azurerm_role_definition" "runners" {
  name        = "${local.name}-manage-runners"
  description = "Create and delete GitHub runner VMs."
  scope       = azurerm_resource_group.runners.id

  permissions {
    actions = [
      "Microsoft.Compute/disks/delete",
      "Microsoft.Compute/disks/read",
      "Microsoft.Compute/disks/write",
      "Microsoft.Compute/virtualMachines/delete",
      "Microsoft.Compute/virtualMachines/instanceView/read",
      "Microsoft.Compute/virtualMachines/read",
      "Microsoft.Compute/virtualMachines/write",
      "Microsoft.Network/networkInterfaces/delete",
      "Microsoft.Network/networkInterfaces/join/action",
      "Microsoft.Network/networkInterfaces/read",
      "Microsoft.Network/networkInterfaces/write",
      "Microsoft.Network/networkSecurityGroups/join/action",
      "Microsoft.Network/networkSecurityGroups/read",
      "Microsoft.Network/publicIPAddresses/delete",
      "Microsoft.Network/publicIPAddresses/join/action",
      "Microsoft.Network/publicIPAddresses/read",
      "Microsoft.Network/publicIPAddresses/write",
      "Microsoft.Resources/subscriptions/resourceGroups/read",
    ]
  }

  assignable_scopes = [azurerm_resource_group.runners.id]
}

resource "azurerm_role_assignment" "control_plane_runners" {
  scope              = azurerm_resource_group.runners.id
  role_definition_id = azurerm_role_definition.runners.role_definition_resource_id
  principal_id       = azurerm_user_assigned_identity.control_plane.principal_id
  principal_type     = "ServicePrincipal"
}

locals {
  subnet_resource_group_id = regex("^(?i)/subscriptions/[^/]+/resourceGroups/[^/]+", var.subnet_id)
}

resource "azurerm_role_definition" "subnet" {
  name        = "${local.name}-join-subnet"
  description = "Connect GitHub runner VMs to their subnet."
  scope       = local.subnet_resource_group_id

  permissions {
    actions = [
      "Microsoft.Network/virtualNetworks/subnets/join/action",
      "Microsoft.Network/virtualNetworks/subnets/read",
    ]
  }

  assignable_scopes = [local.subnet_resource_group_id]
}

resource "azurerm_role_assignment" "control_plane_subnet" {
  scope              = var.subnet_id
  role_definition_id = azurerm_role_definition.subnet.role_definition_resource_id
  principal_id       = azurerm_user_assigned_identity.control_plane.principal_id
  principal_type     = "ServicePrincipal"
}

resource "azurerm_role_assignment" "control_plane_images" {
  for_each = var.image_access

  scope                = each.value
  role_definition_name = "Reader"
  principal_id         = azurerm_user_assigned_identity.control_plane.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "control_plane_identities" {
  for_each = var.runner_identities

  scope                = each.value
  role_definition_name = "Managed Identity Operator"
  principal_id         = azurerm_user_assigned_identity.control_plane.principal_id
  principal_type       = "ServicePrincipal"
}
