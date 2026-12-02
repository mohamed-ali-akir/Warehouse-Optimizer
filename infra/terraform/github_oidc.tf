# GitHub Actions -> Azure sans secret : fédération OIDC (le workflow reçoit un jeton à durée
# de vie courte, uniquement pour la branche autorisée du dépôt autorisé).

resource "azuread_application" "github" {
  count        = var.create_github_oidc ? 1 : 0
  display_name = "github-${local.name}-deploy"
  owners       = [data.azurerm_client_config.current.object_id]
}

resource "azuread_service_principal" "github" {
  count     = var.create_github_oidc ? 1 : 0
  client_id = azuread_application.github[0].client_id
  owners    = [data.azurerm_client_config.current.object_id]
}

resource "azuread_application_federated_identity_credential" "github_main" {
  count          = var.create_github_oidc ? 1 : 0
  application_id = azuread_application.github[0].id
  display_name   = "github-${var.github_branch}"
  description    = "Déploiement depuis ${var.github_repository} (${var.github_branch})"
  audiences      = ["api://AzureADTokenExchange"]
  issuer         = "https://token.actions.githubusercontent.com"
  subject        = "repo:${var.github_repository}:ref:refs/heads/${var.github_branch}"

  lifecycle {
    precondition {
      condition     = var.github_repository != ""
      error_message = "Renseignez github_repository (propriétaire/nom) pour créer la fédération OIDC."
    }
  }
}

# Droits minimaux : pousser des images dans l'ACR et mettre à jour les applications du groupe.
resource "azurerm_role_assignment" "github_acr_push" {
  count                = var.create_github_oidc ? 1 : 0
  scope                = azurerm_container_registry.this.id
  role_definition_name = "AcrPush"
  principal_id         = azuread_service_principal.github[0].object_id
}

resource "azurerm_role_assignment" "github_rg_contributor" {
  count                = var.create_github_oidc ? 1 : 0
  scope                = azurerm_resource_group.this.id
  role_definition_name = "Contributor"
  principal_id         = azuread_service_principal.github[0].object_id
}
