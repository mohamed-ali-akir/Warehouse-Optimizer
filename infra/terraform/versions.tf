terraform {
  required_version = ">= 1.6"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.15"
    }
    azuread = {
      source  = "hashicorp/azuread"
      version = "~> 3.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # État local par défaut (simple pour un projet étudiant). Pour travailler à plusieurs,
  # utiliser un backend distant, par exemple :
  # backend "azurerm" {
  #   resource_group_name  = "rg-tfstate"
  #   storage_account_name = "sttfstateXXXX"
  #   container_name       = "tfstate"
  #   key                  = "warehouse-optimizer.tfstate"
  # }
}

provider "azurerm" {
  features {}
  # L'abonnement vient de ARM_SUBSCRIPTION_ID (voir docs/DEPLOIEMENT.md) : rien en dur ici.
  # Azure for Students : on n'enregistre que les fournisseurs de ressources utiles.
  resource_provider_registrations = "none"
  resource_providers_to_register = [
    "Microsoft.App",
    "Microsoft.ContainerRegistry",
    "Microsoft.ManagedIdentity",
    "Microsoft.OperationalInsights",
  ]
}

provider "azuread" {}
