variable "project" {
  description = "Préfixe des noms de ressources (minuscules et chiffres, 3 à 12 caractères)."
  type        = string
  default     = "whopt"

  validation {
    condition     = can(regex("^[a-z0-9]{3,12}$", var.project))
    error_message = "project : 3 à 12 caractères, minuscules et chiffres uniquement."
  }
}

variable "location" {
  description = "Région Azure. Azure for Students limite parfois les régions autorisées : en cas d'erreur « RequestDisallowedByAzure », essayer swedencentral, westeurope ou northeurope."
  type        = string
  default     = "francecentral"
}

variable "api_image" {
  description = "Image de l'API dans l'ACR (ex. whoptacr1a2b3c.azurecr.io/warehouse-optimizer-api:<sha>). Vide au premier `apply` : seules les ressources de base sont créées, le temps de pousser les images."
  type        = string
  default     = ""
}

variable "web_image" {
  description = "Image du front dans l'ACR (même principe que api_image). Les applications ne sont créées que si les deux images sont renseignées."
  type        = string
  default     = ""
}

variable "max_replicas" {
  description = "Nombre maximal de réplicas par application (min = 0 : arrêt quand il n'y a pas de trafic)."
  type        = number
  default     = 1
}

variable "log_retention_days" {
  description = "Rétention des logs dans Log Analytics (30 jours = minimum, inclus dans le tarif)."
  type        = number
  default     = 30
}

variable "log_daily_quota_gb" {
  description = "Plafond d'ingestion de logs par jour (Go) pour éviter toute surprise de facturation."
  type        = number
  default     = 0.1
}

variable "create_github_oidc" {
  description = "Crée l'application Entra ID et la fédération OIDC pour que GitHub Actions déploie sans secret. Mettre false si le tenant interdit la création d'applications (cas de certains comptes étudiants) et suivre la section « Sans OIDC » de docs/DEPLOIEMENT.md."
  type        = bool
  default     = true
}

variable "github_repository" {
  description = "Dépôt GitHub autorisé à déployer, au format propriétaire/nom (ex. mon-compte/Warehouse-Optimizer)."
  type        = string
  default     = ""

  validation {
    condition     = var.github_repository == "" || can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", var.github_repository))
    error_message = "github_repository doit être au format propriétaire/nom."
  }
}

variable "github_branch" {
  description = "Branche dont les workflows peuvent déployer."
  type        = string
  default     = "main"
}

variable "github_environment" {
  description = "Environnement GitHub du job de déploiement (doit correspondre à `environment:` dans .github/workflows/deploy.yml)."
  type        = string
  default     = "production"
}

variable "github_deploy_role" {
  description = "Rôle du pipeline sur le groupe de ressources (et seulement lui) pour mettre à jour les Container Apps. Contributor par défaut ; un rôle personnalisé limité à Microsoft.App/containerApps/* est possible."
  type        = string
  default     = "Contributor"
}

variable "tags" {
  description = "Étiquettes appliquées à toutes les ressources."
  type        = map(string)
  default = {
    project = "warehouse-optimizer"
    usage   = "portfolio"
  }
}
