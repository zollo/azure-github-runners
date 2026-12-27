# Standard is the cheapest tier with sessions, which make sure that only one
# instance at a time starts runners for a configuration.
resource "azurerm_servicebus_namespace" "this" {
  name                = "${local.name}-bus"
  resource_group_name = local.group.name
  location            = var.location
  sku                 = "Standard"
  local_auth_enabled  = false
  minimum_tls_version = "1.2"
  tags                = local.tags
}

resource "azurerm_servicebus_queue" "scale_up" {
  name                                    = local.queues.scale_up
  namespace_id                            = azurerm_servicebus_namespace.this.id
  requires_session                        = true
  requires_duplicate_detection            = true
  duplicate_detection_history_time_window = "PT10M"
  lock_duration                           = "PT5M"
  max_delivery_count                      = 5
  default_message_ttl                     = "PT${var.job_retention_seconds}S"
}

resource "azurerm_servicebus_queue" "terminate" {
  name                = local.queues.terminate
  namespace_id        = azurerm_servicebus_namespace.this.id
  lock_duration       = "PT1M"
  max_delivery_count  = 10
  default_message_ttl = "PT1H"
}

resource "azurerm_role_assignment" "webhook_queue" {
  for_each = {
    scale_up  = azurerm_servicebus_queue.scale_up.id
    terminate = azurerm_servicebus_queue.terminate.id
  }

  scope                = each.value
  role_definition_name = "Azure Service Bus Data Sender"
  principal_id         = azurerm_user_assigned_identity.webhook.principal_id
  principal_type       = "ServicePrincipal"
}

# Target-based scaling reads the queue length, which takes the Manage right.
resource "azurerm_role_assignment" "control_plane_queue" {
  scope                = azurerm_servicebus_namespace.this.id
  role_definition_name = "Azure Service Bus Data Owner"
  principal_id         = azurerm_user_assigned_identity.control_plane.principal_id
  principal_type       = "ServicePrincipal"
}
