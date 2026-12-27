variable "name" {
  description = "Name of the Function App. Must be globally unique."
  type        = string
}

variable "storage_account_name" {
  description = "Name of the app's storage account. Must be globally unique."
  type        = string
}

variable "resource_group" {
  description = "Resource group for the app."
  type = object({
    id   = string
    name = string
  })
}

variable "location" {
  description = "Azure region. It must support the Flex Consumption plan."
  type        = string
}

variable "identity" {
  description = "User-assigned identity that the app runs as."
  type = object({
    id           = string
    client_id    = string
    principal_id = string
  })
}

variable "app_settings" {
  description = "Settings to add to the ones that every app needs."
  type        = map(string)
}

variable "package" {
  description = "Code package. Set either `path`, a local zip deployed with the Azure CLI, or `url`, which Azure downloads itself."
  type = object({
    path = optional(string)
    url  = optional(string)
  })
}

variable "instance_memory_mb" {
  description = "Memory of one instance: 512, 2048 or 4096."
  type        = number
  default     = 512
}

variable "maximum_instance_count" {
  description = "Most instances to scale out to."
  type        = number
  default     = 40
}

variable "always_ready" {
  description = "Instances to keep warm, by function or group name, such as `{ http = 1 }`. These are billed all the time."
  type        = map(number)
  default     = {}
}

variable "application_insights_connection_string" {
  description = "Connection string for logs and metrics."
  type        = string
}

variable "tags" {
  description = "Tags for all resources."
  type        = map(string)
  default     = {}
}
