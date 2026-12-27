variable "subscription_id" {
  description = "Azure subscription."
  type        = string
}

variable "location" {
  description = "Azure region."
  type        = string
  default     = "eastus2"
}

variable "github_app_id" {
  description = "ID of the GitHub App."
  type        = string
}

variable "github_app_private_key_file" {
  description = "Path of the App's private key (.pem)."
  type        = string
}

variable "webhook_secret" {
  description = "Webhook secret of the App."
  type        = string
  sensitive   = true
}

variable "repository_allow_list" {
  description = "Repositories (`owner/name`) that may start runners."
  type        = list(string)
}
