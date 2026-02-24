# =============================================================================
# Staging Environment - Terragrunt Configuration
# =============================================================================
# This configuration defines the staging environment settings.
# It inherits from the root terragrunt.hcl and provides settings
# that mirror production for testing high availability configurations.
#
# Characteristics:
# - Medium instance sizes
# - Multi-AZ for testing HA configurations
# - Moderate retention periods
# - Deletion protection enabled
# - Production-like redundancy
# =============================================================================

# -----------------------------------------------------------------------------
# Include Root Configuration
# -----------------------------------------------------------------------------
# Include the root terragrunt.hcl to inherit common configuration.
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
  environment = "staging"

  # Environment-specific tags
  env_tags = {
    Environment = local.environment
    CostCenter  = "pre-production"
    Ephemeral   = "false"
  }
}

# =============================================================================
# Environment-Specific Inputs
# =============================================================================
# These inputs override the root configuration for the staging environment.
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
  vpc_cidr             = "10.20.0.0/16"
  enable_nat_gateway   = true
  single_nat_gateway   = false  # Multi-AZ NAT for HA testing
  enable_dns_hostnames = true
  enable_dns_support   = true

  # Subnet configuration
  private_subnet_cidrs  = ["10.20.1.0/24", "10.20.2.0/24", "10.20.3.0/24"]
  public_subnet_cidrs   = ["10.20.101.0/24", "10.20.102.0/24", "10.20.103.0/24"]
  database_subnet_cidrs = ["10.20.201.0/24", "10.20.202.0/24", "10.20.203.0/24"]

  # VPC Flow Logs
  enable_flow_logs          = true
  flow_logs_retention_days  = 30

  # ---------------------------------------------------------------------------
  # EKS Configuration
  # ---------------------------------------------------------------------------
  cluster_name    = "gitops-platform-staging"
  cluster_version = "1.29"

  # Node groups - medium instances for staging
  node_groups = {
    general = {
      name           = "general-staging"
      instance_types = ["t3.large", "t3a.large"]
      min_size       = 2
      max_size       = 6
      desired_size   = 3

      labels = {
        role        = "general"
        environment = "staging"
      }

      taints = []
    }

    compute = {
      name           = "compute-staging"
      instance_types = ["c5.xlarge", "c5a.xlarge"]
      min_size       = 0
      max_size       = 4
      desired_size   = 1

      labels = {
        role        = "compute"
        environment = "staging"
      }

      taints = [
        {
          key    = "workload"
          value  = "compute"
          effect = "NO_SCHEDULE"
        }
      ]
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
    aws-efs-csi-driver = {
      most_recent = true
    }
  }

  # Enable cluster autoscaler
  enable_cluster_autoscaler = true

  # ---------------------------------------------------------------------------
  # RDS Configuration
  # ---------------------------------------------------------------------------
  db_instance_class         = "db.t3.medium"
  db_allocated_storage      = 50
  db_max_allocated_storage  = 200
  db_multi_az               = true   # Multi-AZ for HA testing
  db_deletion_protection    = true   # Enable deletion protection
  db_backup_retention_period = 14    # Two weeks retention
  db_skip_final_snapshot    = false  # Create final snapshot

  db_engine         = "postgres"
  db_engine_version = "15.4"
  db_name           = "gitops_staging"
  db_username       = "gitops_admin"

  # Performance Insights
  db_performance_insights_enabled          = true
  db_performance_insights_retention_period = 7

  # Enhanced monitoring
  db_monitoring_interval = 60
  db_monitoring_role_arn = ""  # Will be created by module

  # Read replica for testing
  create_read_replica = true
  read_replica_instance_class = "db.t3.small"

  # ---------------------------------------------------------------------------
  # S3 Configuration
  # ---------------------------------------------------------------------------
  s3_bucket_prefix = "gitops-platform-staging"

  # Lifecycle rules - moderate retention
  s3_lifecycle_rules = {
    logs = {
      enabled                       = true
      expiration_days               = 90
      noncurrent_version_expiration = 30
      transition_to_ia_days         = 30
      transition_to_glacier_days    = 60
    }
    artifacts = {
      enabled                       = true
      expiration_days               = 60
      noncurrent_version_expiration = 14
      transition_to_ia_days         = 30
    }
    backups = {
      enabled                       = true
      expiration_days               = 180
      noncurrent_version_expiration = 90
      transition_to_ia_days         = 30
      transition_to_glacier_days    = 90
    }
  }

  s3_versioning_enabled = true

  # Enable replication for testing DR procedures
  enable_cross_region_replication = true
  replication_destination_region  = "us-east-1"

  # ---------------------------------------------------------------------------
  # IAM Configuration
  # ---------------------------------------------------------------------------
  create_admin_role     = true
  create_developer_role = true
  create_readonly_role  = true
  create_cicd_role      = true

  # Service accounts for Kubernetes
  create_service_accounts = true
  service_accounts = [
    "cert-manager",
    "external-dns",
    "cluster-autoscaler",
    "aws-load-balancer-controller",
  ]

  # ---------------------------------------------------------------------------
  # Monitoring Configuration
  # ---------------------------------------------------------------------------
  enable_cloudwatch_logs        = true
  cloudwatch_log_retention_days = 30

  # CloudWatch Alarms
  enable_cpu_alarm    = true
  enable_memory_alarm = true
  enable_disk_alarm   = true

  cpu_alarm_threshold    = 80
  memory_alarm_threshold = 80
  disk_alarm_threshold   = 80

  # SNS topic for alerts
  create_sns_topic = true
  alert_email      = "platform-team-staging@example.com"

  # ---------------------------------------------------------------------------
  # Security Configuration
  # ---------------------------------------------------------------------------
  enable_encryption       = true
  kms_key_deletion_window = 14

  # Security groups - more restrictive than dev
  allowed_cidr_blocks = ["10.0.0.0/8", "172.16.0.0/12"]

  # Enable AWS Config
  enable_aws_config = true

  # Enable GuardDuty
  enable_guardduty = true

  # ---------------------------------------------------------------------------
  # Backup Configuration
  # ---------------------------------------------------------------------------
  enable_aws_backup     = true
  backup_retention_days = 30
  backup_schedule       = "cron(0 5 ? * * *)"  # Daily at 5 AM UTC

  # ---------------------------------------------------------------------------
  # Cost Optimization
  # ---------------------------------------------------------------------------
  enable_spot_instances = true
  spot_max_price        = "0.10"

  # Reserved capacity (staging uses some reserved)
  use_reserved_instances = false
}

# =============================================================================
# Module Dependencies
# =============================================================================
# Define dependencies between modules to ensure proper creation order.
# =============================================================================

# -----------------------------------------------------------------------------
# VPC Module
# -----------------------------------------------------------------------------
dependency "vpc" {
  config_path = "../../modules/vpc"

  mock_outputs = {
    vpc_id              = "vpc-mock-staging-12345"
    private_subnet_ids  = ["subnet-mock-1", "subnet-mock-2", "subnet-mock-3"]
    public_subnet_ids   = ["subnet-mock-4", "subnet-mock-5", "subnet-mock-6"]
    database_subnet_ids = ["subnet-mock-7", "subnet-mock-8", "subnet-mock-9"]
    nat_gateway_ids     = ["nat-mock-1", "nat-mock-2", "nat-mock-3"]
  }

  mock_outputs_allowed_terraform_commands = ["validate", "plan"]
}

# -----------------------------------------------------------------------------
# EKS Module
# -----------------------------------------------------------------------------
dependency "eks" {
  config_path = "../../modules/eks"

  mock_outputs = {
    cluster_id                         = "gitops-platform-staging"
    cluster_endpoint                   = "https://mock-eks-endpoint.us-west-2.eks.amazonaws.com"
    cluster_certificate_authority_data = "mock-ca-data"
    cluster_security_group_id          = "sg-mock-eks-12345"
    node_security_group_id             = "sg-mock-node-12345"
    oidc_provider_arn                  = "arn:aws:iam::123456789012:oidc-provider/mock"
    cluster_iam_role_arn               = "arn:aws:iam::123456789012:role/mock-eks-role"
  }

  mock_outputs_allowed_terraform_commands = ["validate", "plan"]
}

# -----------------------------------------------------------------------------
# RDS Module
# -----------------------------------------------------------------------------
dependency "rds" {
  config_path = "../../modules/rds"

  mock_outputs = {
    db_instance_endpoint    = "mock-db.123456789012.us-west-2.rds.amazonaws.com:5432"
    db_instance_id          = "gitops-platform-staging-db"
    db_security_group_id    = "sg-mock-rds-12345"
    db_subnet_group_name    = "mock-db-subnet-group"
    read_replica_endpoint   = "mock-db-replica.123456789012.us-west-2.rds.amazonaws.com:5432"
  }

  mock_outputs_allowed_terraform_commands = ["validate", "plan"]
}

# -----------------------------------------------------------------------------
# S3 Module
# -----------------------------------------------------------------------------
dependency "s3" {
  config_path = "../../modules/s3"

  mock_outputs = {
    bucket_id           = "gitops-platform-staging-artifacts"
    bucket_arn          = "arn:aws:s3:::gitops-platform-staging-artifacts"
    bucket_domain_name  = "gitops-platform-staging-artifacts.s3.amazonaws.com"
    logs_bucket_id      = "gitops-platform-staging-logs"
    backups_bucket_id   = "gitops-platform-staging-backups"
  }

  mock_outputs_allowed_terraform_commands = ["validate", "plan"]
}

# -----------------------------------------------------------------------------
# IAM Module
# -----------------------------------------------------------------------------
dependency "iam" {
  config_path = "../../modules/iam"

  mock_outputs = {
    admin_role_arn     = "arn:aws:iam::123456789012:role/gitops-staging-admin"
    developer_role_arn = "arn:aws:iam::123456789012:role/gitops-staging-developer"
    readonly_role_arn  = "arn:aws:iam::123456789012:role/gitops-staging-readonly"
    cicd_role_arn      = "arn:aws:iam::123456789012:role/gitops-staging-cicd"
  }

  mock_outputs_allowed_terraform_commands = ["validate", "plan"]
}

# =============================================================================
# Generate Variables File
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

    variable "database_subnet_ids" {
      description = "Database subnet IDs from VPC module"
      type        = list(string)
      default     = []
    }
  EOF
}

# =============================================================================
# Hooks for Staging Environment
# =============================================================================

terraform {
  before_hook "staging_validation" {
    commands = ["apply"]
    execute  = ["echo", "Applying to STAGING environment - ensure changes have been tested in dev first"]
  }

  after_hook "notify_staging_deploy" {
    commands     = ["apply"]
    execute      = ["echo", "Staging deployment completed - consider running integration tests"]
    run_on_error = false
  }
}
