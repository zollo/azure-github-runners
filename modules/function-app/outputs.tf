output "id" {
  description = "Resource ID of the Function App."
  value       = azapi_resource.this.id
}

output "name" {
  description = "Name of the Function App."
  value       = azapi_resource.this.name
}

output "hostname" {
  description = "Default host name of the Function App."
  value       = azapi_resource.this.output.hostname
}
