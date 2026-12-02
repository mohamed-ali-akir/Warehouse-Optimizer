output "resource_group" {
  description = "Groupe de ressources."
  value       = azurerm_resource_group.this.name
}

output "acr_name" {
  description = "Nom du registre (variable GitHub ACR_NAME)."
  value       = azurerm_container_registry.this.name
}

output "acr_login_server" {
  description = "Serveur de connexion du registre, préfixe des images."
  value       = azurerm_container_registry.this.login_server
}

output "api_app_name" {
  description = "Nom de la Container App de l'API (variable GitHub API_APP_NAME)."
  value       = local.api_name
}

output "web_app_name" {
  description = "Nom de la Container App du front (variable GitHub WEB_APP_NAME)."
  value       = local.web_name
}

output "web_url" {
  description = "URL publique de l'interface."
  value       = local.deploy_apps ? "https://${azurerm_container_app.web[0].ingress[0].fqdn}" : null
}

output "api_url" {
  description = "URL publique de l'API (documentation sur /docs)."
  value       = local.deploy_apps ? "https://${azurerm_container_app.api[0].ingress[0].fqdn}" : null
}

output "github_variables" {
  description = "Variables à créer dans GitHub (Settings > Secrets and variables > Actions > Variables)."
  value = {
    AZURE_CLIENT_ID       = var.create_github_oidc ? azuread_application.github[0].client_id : "(à créer manuellement)"
    AZURE_TENANT_ID       = data.azurerm_client_config.current.tenant_id
    AZURE_SUBSCRIPTION_ID = data.azurerm_client_config.current.subscription_id
    AZURE_RESOURCE_GROUP  = azurerm_resource_group.this.name
    ACR_NAME              = azurerm_container_registry.this.name
    API_APP_NAME          = local.api_name
    WEB_APP_NAME          = local.web_name
  }
}
