resource "azurerm_key_vault" "this" {
  name                       = local.name
  resource_group_name        = local.group.name
  location                   = var.location
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  rbac_authorization_enabled = true
  soft_delete_retention_days = 7
  tags                       = local.tags
}

# Whoever runs Terraform has to be able to write the secrets.
resource "azurerm_role_assignment" "deployer_secrets" {
  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = data.azurerm_client_config.current.object_id
}

resource "time_sleep" "deployer_secrets" {
  create_duration = "60s"
  triggers        = { assignment = azurerm_role_assignment.deployer_secrets.id }
}

resource "azurerm_key_vault_secret" "github_app" {
  for_each = {
    private-key    = "private_key"
    webhook-secret = "webhook_secret"
  }

  name             = "github-app-${each.key}"
  key_vault_id     = azurerm_key_vault.this.id
  value_wo         = var.github_app[each.value]
  value_wo_version = nonsensitive(var.github_app.secrets_version)
  tags             = local.tags

  depends_on = [time_sleep.deployer_secrets]
}

# Each app can read only the secret that it needs.
resource "azurerm_role_assignment" "webhook_secret" {
  scope                = azurerm_key_vault_secret.github_app["webhook-secret"].resource_versionless_id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.webhook.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "control_plane_secret" {
  scope                = azurerm_key_vault_secret.github_app["private-key"].resource_versionless_id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.control_plane.principal_id
  principal_type       = "ServicePrincipal"
}
