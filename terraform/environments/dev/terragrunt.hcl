# =============================================================================
# Development Environment - Terragrunt Configuration
# =============================================================================
# This configuration defines the development environment settings.
# It inherits from the root terragrunt.hcl and overrides specific values
# for development use cases.
#
# Characteristics:
# - Smaller instance sizes for cost optimization
# - Single NAT gateway (not HA)
# - Shorter retention periods
# - Deletion protection disabled for easier cleanup
# - Minimal redundancy
# =============================================================================

# -----------------------------------------------------------------------------
# Include Root Configuration
# -----------------------------------------------------------------------------
# Include the root terragrunt.hcl to inherit common configuration.
# The 'find_in_parent_folders()' function traverses up the directory tree
# to find the root configuration.
# -----------------------------------------------------------------------------

include "root" {
  path = find_in_parent_folders()
}

# -----------------------------------------------------------------------------
# Local Variables
# -----------------------------------------------------------------------------
# Environment-specific local variables
# -----------------------------------------------------------------------------

locals {
  environment = "dev"

  # Environment-specific tags
  env_tags = {
    Environment = local.environment
    CostCenter  = "development"
    Ephemeral   = "true"
  }
}

# =============================================================================
# Environment-Specific Inputs
# =============================================================================
# These inputs override the root configuration for the dev environment.
# =============================================================================

inputs = {
  # ---------------------------------------------------------------------------
  # Environment Configuration
  # ---------------------------------------------------------------------------
  environment = local.environment

  # Merge environment-specific tags with common tags
  common_tags = merge(
    include.root.inputs.common_tags,
    local.env_tags,
  )

  # ---------------------------------------------------------------------------
  # VPC Configuration
  # ---------------------------------------------------------------------------
  vpc_cidr             = "10.10.0.0/16"
  enable_nat_gateway   = true
  single_nat_gateway   = true  # Single NAT for cost savings
  enable_dns_hostnames = true
  enable_dns_support   = true

  # Subnet configuration
  private_subnet_cidrs = ["10.10.1.0/24", "10.10.2.0/24", "10.10.3.0/24"]
  public_subnet_cidrs  = ["10.10.101.0/24", "10.10.102.0/24", "10.10.103.0/24"]
  database_subnet_cidrs = ["10.10.201.0/24", "10.10.202.0/24", "10.10.203.0/24"]

  # ---------------------------------------------------------------------------
  # EKS Configuration
  # ---------------------------------------------------------------------------
  cluster_name    = "gitops-platform-dev"
  cluster_version = "1.29"

  # Node groups - smaller instances for dev
  node_groups = {
    general = {
      name           = "general-dev"
      instance_types = ["t3.medium"]
      min_size       = 1
      max_size       = 3
      desired_size   = 2

      labels = {
        role        = "general"
        environment = "dev"
      }

      taints = []
    }
  }

  # EKS managed add-ons
  cluster_addons = {
    coredns = {
      most_recent = true
    }
    kube-proxy = {
      most_recent = true
    }
    vpc-cni = {
      most_recent = true
    }
    aws-ebs-csi-driver = {
      most_recent = true
    }
  }

  # ---------------------------------------------------------------------------
  # RDS Configuration
  # ---------------------------------------------------------------------------
  db_instance_class         = "db.t3.small"
  db_allocated_storage      = 20
  db_max_allocated_storage  = 50
  db_multi_az               = false  # Single AZ for dev
  db_deletion_protection    = false  # Allow deletion in dev
  db_backup_retention_period = 7     # Shorter retention
  db_skip_final_snapshot    = true   # Skip final snapshot in dev

  db_engine         = "postgres"
  db_engine_version = "15.4"
  db_name           = "gitops_dev"
  db_username       = "gitops_admin"

  # Performance Insights (disabled for cost savings)
  db_performance_insights_enabled = false

  # ---------------------------------------------------------------------------
  # S3 Configuration
  # ---------------------------------------------------------------------------
  s3_bucket_prefix = "gitops-platform-dev"

  # Lifecycle rules - shorter retention for dev
  s3_lifecycle_rules = {
    logs = {
      enabled                       = true
      expiration_days               = 30
      noncurrent_version_expiration = 7
    }
    artifacts = {
      enabled                       = true
      expiration_days               = 14
      noncurrent_version_expiration = 3
    }
  }

  # Versioning enabled but with short retention
  s3_versioning_enabled = true

  # ---------------------------------------------------------------------------
  # IAM Configuration
  # ---------------------------------------------------------------------------
  create_admin_role     = true
  create_developer_role = true
  create_readonly_role  = true

  # Allowed IAM users/roles (development team)
  allowed_account_ids = []

  # ---------------------------------------------------------------------------
  # Monitoring Configuration
  # ---------------------------------------------------------------------------
  enable_cloudwatch_logs        = true
  cloudwatch_log_retention_days = 7  # Short retention for dev

  # Alarms (minimal for dev)
  enable_cpu_alarm    = false
  enable_memory_alarm = false

  # ---------------------------------------------------------------------------
  # Security Configuration
  # ---------------------------------------------------------------------------
  enable_encryption = true
  kms_key_deletion_window = 7

  # Less restrictive security groups for development
  allowed_cidr_blocks = ["0.0.0.0/0"]  # More permissive for dev

  # ---------------------------------------------------------------------------
  # Cost Optimization
  # ---------------------------------------------------------------------------
  enable_spot_instances = true
  spot_max_price        = "0.05"
}

# =============================================================================
# Module Dependencies
# =============================================================================
# Define dependencies between modules to ensure proper creation order.
# Terragrunt will automatically handle the dependency graph.
# =============================================================================

# -----------------------------------------------------------------------------
# VPC Module
# -----------------------------------------------------------------------------
dependency "vpc" {
  config_path = "../../modules/vpc"

  # Mock outputs for plan when dependency hasn't been applied
  mock_outputs = {
    vpc_id             = "vpc-mock-dev-12345"
    private_subnet_ids = ["subnet-mock-1", "subnet-mock-2", "subnet-mock-3"]
    public_subnet_ids  = ["subnet-mock-4", "subnet-mock-5", "subnet-mock-6"]
    database_subnet_ids = ["subnet-mock-7", "subnet-mock-8", "subnet-mock-9"]
  }

  mock_outputs_allowed_terraform_commands = ["validate", "plan"]
}

# -----------------------------------------------------------------------------
# EKS Module
# -----------------------------------------------------------------------------
dependency "eks" {
  config_path = "../../modules/eks"

  # Mock outputs for plan when dependency hasn't been applied
  mock_outputs = {
    cluster_id                      = "gitops-platform-dev"
    cluster_endpoint                = "https://mock-eks-endpoint.us-west-2.eks.amazonaws.com"
    cluster_certificate_authority_data = "mock-ca-data"
    cluster_security_group_id       = "sg-mock-eks-12345"
    node_security_group_id          = "sg-mock-node-12345"
    oidc_provider_arn               = "arn:aws:iam::123456789012:oidc-provider/mock"
  }

  mock_outputs_allowed_terraform_commands = ["validate", "plan"]
}

# -----------------------------------------------------------------------------
# RDS Module
# -----------------------------------------------------------------------------
dependency "rds" {
  config_path = "../../modules/rds"

  # Mock outputs for plan when dependency hasn't been applied
  mock_outputs = {
    db_instance_endpoint = "mock-db.123456789012.us-west-2.rds.amazonaws.com:5432"
    db_instance_id       = "gitops-platform-dev-db"
    db_security_group_id = "sg-mock-rds-12345"
  }

  mock_outputs_allowed_terraform_commands = ["validate", "plan"]
}

# -----------------------------------------------------------------------------
# S3 Module
# -----------------------------------------------------------------------------
dependency "s3" {
  config_path = "../../modules/s3"

  # Mock outputs for plan when dependency hasn't been applied
  mock_outputs = {
    bucket_id          = "gitops-platform-dev-artifacts"
    bucket_arn         = "arn:aws:s3:::gitops-platform-dev-artifacts"
    bucket_domain_name = "gitops-platform-dev-artifacts.s3.amazonaws.com"
  }

  mock_outputs_allowed_terraform_commands = ["validate", "plan"]
}

# -----------------------------------------------------------------------------
# IAM Module
# -----------------------------------------------------------------------------
dependency "iam" {
  config_path = "../../modules/iam"

  # Mock outputs for plan when dependency hasn't been applied
  mock_outputs = {
    admin_role_arn     = "arn:aws:iam::123456789012:role/gitops-dev-admin"
    developer_role_arn = "arn:aws:iam::123456789012:role/gitops-dev-developer"
    readonly_role_arn  = "arn:aws:iam::123456789012:role/gitops-dev-readonly"
  }

  mock_outputs_allowed_terraform_commands = ["validate", "plan"]
}

# =============================================================================
# Generate Variables File
# =============================================================================
# Generate a variables file with dependency outputs.
# =============================================================================

generate "dependency_vars" {
  path      = "dependency_vars.tf"
  if_exists = "overwrite_terragrunt"
  contents  = <<-EOF
    # Generated by Terragrunt - DO NOT EDIT
    # Dependency outputs from other modules

    variable "vpc_id" {
      description = "VPC ID from VPC module"
      type        = string
      default     = ""
    }

    variable "private_subnet_ids" {
      description = "Private subnet IDs from VPC module"
      type        = list(string)
      default     = []
    }

    variable "public_subnet_ids" {
      description = "Public subnet IDs from VPC module"
      type        = list(string)
      default     = []
    }
  EOF
}
