output "webhook_url" {
  description = "Webhook URL for the GitHub App."
  value       = "https://${module.webhook.hostname}/webhook"
}

output "runner_labels" {
  description = "Labels of each runner configuration."
  value       = local.labels
}

output "runner_resource_group_name" {
  description = "Resource group of the runner VMs."
  value       = azurerm_resource_group.runners.name
}

output "function_app_names" {
  description = "Names of the Function Apps."
  value = {
    webhook       = module.webhook.name
    control_plane = module.control_plane.name
  }
}

output "application_insights_id" {
  description = "Application Insights with the control plane's logs."
  value       = azurerm_application_insights.this.id
}

output "control_plane_principal_id" {
  description = "Principal ID of the identity that manages the VMs."
  value       = azurerm_user_assigned_identity.control_plane.principal_id
}
