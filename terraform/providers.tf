# =============================================================================
# Terraform Provider Configuration
# =============================================================================
# This file defines the required providers and their version constraints
# for the GitOps Platform infrastructure.
# =============================================================================

terraform {
  # ---------------------------------------------------------------------------
  # Terraform Version Constraint
  # ---------------------------------------------------------------------------
  required_version = ">= 1.5.0"

  # ---------------------------------------------------------------------------
  # Required Providers
  # ---------------------------------------------------------------------------
  required_providers {
    # AWS Provider - Primary cloud provider
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }

    # Kubernetes Provider - For EKS cluster management
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.25"
    }

    # Helm Provider - For deploying Helm charts
    helm = {
      source  = "hashicorp/helm"
      version = "~> 2.12"
    }

    # Random Provider - For generating random values
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }

    # TLS Provider - For certificate management
    tls = {
      source  = "hashicorp/tls"
      version = "~> 4.0"
    }

    # Null Provider - For null resources and triggers
    null = {
      source  = "hashicorp/null"
      version = "~> 3.2"
    }

    # Local Provider - For local file operations
    local = {
      source  = "hashicorp/local"
      version = "~> 2.4"
    }

    # Time Provider - For time-based resources
    time = {
      source  = "hashicorp/time"
      version = "~> 0.10"
    }
  }
}

# =============================================================================
# AWS Provider Configuration
# =============================================================================
# The primary AWS provider configuration. Region and other settings are
# typically provided via Terragrunt or environment variables.
# =============================================================================

provider "aws" {
  # Region is typically set via:
  # - Terragrunt inputs
  # - Environment variable: AWS_REGION
  # - AWS CLI configuration

  # Uncomment and modify for specific region
  # region = var.aws_region

  # ---------------------------------------------------------------------------
  # Default Tags - Applied to all resources
  # ---------------------------------------------------------------------------
  default_tags {
    tags = {
      Project     = "gitops-platform"
      ManagedBy   = "terraform"
      Repository  = "gitops-platform"
    }
  }

  # ---------------------------------------------------------------------------
  # Assume Role Configuration (Optional)
  # ---------------------------------------------------------------------------
  # Uncomment to assume a specific IAM role
  # assume_role {
  #   role_arn     = "arn:aws:iam::ACCOUNT_ID:role/TerraformRole"
  #   session_name = "TerraformSession"
  #   external_id  = "EXTERNAL_ID"  # Optional
  # }

  # ---------------------------------------------------------------------------
  # Custom Endpoints (Optional)
  # ---------------------------------------------------------------------------
  # Useful for LocalStack or other local development environments
  # endpoints {
  #   s3       = "http://localhost:4566"
  #   dynamodb = "http://localhost:4566"
  #   ec2      = "http://localhost:4566"
  #   sts      = "http://localhost:4566"
  # }

  # Skip various checks for development/testing
  # skip_metadata_api_check     = true
  # skip_credentials_validation = true
  # skip_requesting_account_id  = true
}

# =============================================================================
# AWS Provider - Secondary Region (for disaster recovery)
# =============================================================================
# Uncomment for multi-region deployments

# provider "aws" {
#   alias  = "secondary"
#   region = var.secondary_region
#
#   default_tags {
#     tags = {
#       Project     = "gitops-platform"
#       ManagedBy   = "terraform"
#       Repository  = "gitops-platform"
#       Region      = "secondary"
#     }
#   }
# }

# =============================================================================
# Kubernetes Provider Configuration
# =============================================================================
# Configured to authenticate with EKS cluster after it's created.
# Uses data sources to dynamically configure authentication.
# =============================================================================

# Uncomment after EKS cluster is created
# data "aws_eks_cluster" "cluster" {
#   name = var.cluster_name
# }
#
# data "aws_eks_cluster_auth" "cluster" {
#   name = var.cluster_name
# }

provider "kubernetes" {
  # Configuration will be provided by Terragrunt or after EKS creation
  # host                   = data.aws_eks_cluster.cluster.endpoint
  # cluster_ca_certificate = base64decode(data.aws_eks_cluster.cluster.certificate_authority[0].data)
  # token                  = data.aws_eks_cluster_auth.cluster.token

  # Alternative: Use kubeconfig file
  # config_path    = "~/.kube/config"
  # config_context = "arn:aws:eks:us-west-2:123456789012:cluster/my-cluster"
}

# =============================================================================
# Helm Provider Configuration
# =============================================================================
# Configured to work with the Kubernetes provider for chart deployments.
# =============================================================================

provider "helm" {
  kubernetes {
    # Configuration will be provided by Terragrunt or after EKS creation
    # host                   = data.aws_eks_cluster.cluster.endpoint
    # cluster_ca_certificate = base64decode(data.aws_eks_cluster.cluster.certificate_authority[0].data)
    # token                  = data.aws_eks_cluster_auth.cluster.token

    # Alternative: Use kubeconfig file
    # config_path    = "~/.kube/config"
    # config_context = "arn:aws:eks:us-west-2:123456789012:cluster/my-cluster"
  }

  # Registry configuration for private Helm repositories
  # registry {
  #   url      = "oci://registry.example.com"
  #   username = var.helm_registry_username
  #   password = var.helm_registry_password
  # }
}
