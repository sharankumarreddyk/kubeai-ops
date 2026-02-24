# =============================================================================
# Production Environment - Terragrunt Configuration
# =============================================================================
# This configuration defines the production environment settings.
# It inherits from the root terragrunt.hcl and provides settings
# optimized for production workloads with maximum reliability.
#
# Characteristics:
# - Larger instance sizes for production workloads
# - Multi-AZ everything for high availability
# - Longer retention periods for compliance
# - Deletion protection enabled everywhere
# - Maximum redundancy and fault tolerance
# - Enhanced security and monitoring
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
  environment = "prod"

  # Environment-specific tags
  env_tags = {
    Environment       = local.environment
    CostCenter        = "production"
    Ephemeral         = "false"
    DataClassification = "confidential"
    Compliance        = "required"
  }
}

# =============================================================================
# Environment-Specific Inputs
# =============================================================================
# These inputs override the root configuration for the production environment.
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
  vpc_cidr             = "10.30.0.0/16"
  enable_nat_gateway   = true
  single_nat_gateway   = false  # Multi-AZ NAT for HA
  enable_dns_hostnames = true
  enable_dns_support   = true

  # Subnet configuration - larger CIDR blocks for production scale
  private_subnet_cidrs  = ["10.30.0.0/20", "10.30.16.0/20", "10.30.32.0/20"]
  public_subnet_cidrs   = ["10.30.100.0/22", "10.30.104.0/22", "10.30.108.0/22"]
  database_subnet_cidrs = ["10.30.200.0/24", "10.30.201.0/24", "10.30.202.0/24"]

  # VPC Flow Logs - extended retention for compliance
  enable_flow_logs         = true
  flow_logs_retention_days = 365

  # VPC Endpoints for private connectivity
  enable_vpc_endpoints = true
  vpc_endpoints = [
    "s3",
    "dynamodb",
    "ecr.api",
    "ecr.dkr",
    "ecs",
    "logs",
    "monitoring",
    "kms",
    "secretsmanager",
    "ssm",
    "ssmmessages",
    "ec2messages",
    "sts",
  ]

  # ---------------------------------------------------------------------------
  # EKS Configuration
  # ---------------------------------------------------------------------------
  cluster_name    = "gitops-platform-prod"
  cluster_version = "1.29"

  # Enable private endpoint only for production
  cluster_endpoint_private_access = true
  cluster_endpoint_public_access  = true  # Can be false if using VPN
  cluster_endpoint_public_access_cidrs = ["YOUR_OFFICE_IP/32"]  # Restrict access

  # Node groups - larger instances for production
  node_groups = {
    general = {
      name           = "general-prod"
      instance_types = ["m5.xlarge", "m5a.xlarge", "m6i.xlarge"]
      min_size       = 3
      max_size       = 20
      desired_size   = 6

      labels = {
        role        = "general"
        environment = "prod"
      }

      taints = []

      # Use launch template for additional customization
      use_custom_launch_template = true

      # Instance requirements
      capacity_type = "ON_DEMAND"

      # Update config
      update_config = {
        max_unavailable_percentage = 25
      }
    }

    compute = {
      name           = "compute-prod"
      instance_types = ["c5.2xlarge", "c5a.2xlarge", "c6i.2xlarge"]
      min_size       = 2
      max_size       = 15
      desired_size   = 4

      labels = {
        role        = "compute"
        environment = "prod"
      }

      taints = [
        {
          key    = "workload"
          value  = "compute"
          effect = "NO_SCHEDULE"
        }
      ]

      capacity_type = "ON_DEMAND"
    }

    memory = {
      name           = "memory-prod"
      instance_types = ["r5.xlarge", "r5a.xlarge", "r6i.xlarge"]
      min_size       = 1
      max_size       = 10
      desired_size   = 2

      labels = {
        role        = "memory"
        environment = "prod"
      }

      taints = [
        {
          key    = "workload"
          value  = "memory"
          effect = "NO_SCHEDULE"
        }
      ]

      capacity_type = "ON_DEMAND"
    }

    spot = {
      name           = "spot-prod"
      instance_types = ["m5.large", "m5a.large", "m6i.large", "t3.large"]
      min_size       = 0
      max_size       = 10
      desired_size   = 2

      labels = {
        role        = "spot"
        environment = "prod"
        lifecycle   = "spot"
      }

      taints = [
        {
          key    = "lifecycle"
          value  = "spot"
          effect = "NO_SCHEDULE"
        }
      ]

      capacity_type = "SPOT"
    }
  }

  # EKS managed add-ons
  cluster_addons = {
    coredns = {
      most_recent = true
      configuration_values = jsonencode({
        replicaCount = 3
      })
    }
    kube-proxy = {
      most_recent = true
    }
    vpc-cni = {
      most_recent = true
      configuration_values = jsonencode({
        enableNetworkPolicy = "true"
      })
    }
    aws-ebs-csi-driver = {
      most_recent = true
    }
    aws-efs-csi-driver = {
      most_recent = true
    }
    adot = {
      most_recent = true
    }
  }

  # Enable cluster autoscaler
  enable_cluster_autoscaler = true

  # Enable secrets encryption
  cluster_encryption_config = {
    provider_key_arn = ""  # Will be created by KMS module
    resources        = ["secrets"]
  }

  # ---------------------------------------------------------------------------
  # RDS Configuration
  # ---------------------------------------------------------------------------
  db_instance_class         = "db.r5.xlarge"
  db_allocated_storage      = 200
  db_max_allocated_storage  = 1000
  db_multi_az               = true   # Multi-AZ is mandatory for production
  db_deletion_protection    = true   # Deletion protection is mandatory
  db_backup_retention_period = 35    # Maximum retention (35 days)
  db_skip_final_snapshot    = false  # Always create final snapshot
  db_copy_tags_to_snapshot  = true

  db_engine         = "postgres"
  db_engine_version = "15.4"
  db_name           = "gitops_prod"
  db_username       = "gitops_admin"

  # Storage
  db_storage_type       = "gp3"
  db_storage_throughput = 500
  db_iops               = 12000

  # Performance Insights - full retention
  db_performance_insights_enabled          = true
  db_performance_insights_retention_period = 731  # 2 years

  # Enhanced monitoring
  db_monitoring_interval = 30

  # Read replicas
  create_read_replica         = true
  read_replica_count          = 2
  read_replica_instance_class = "db.r5.large"

  # Cross-region replica for DR
  create_cross_region_replica = true
  cross_region_replica_region = "us-east-1"

  # Maintenance window
  db_maintenance_window       = "sun:03:00-sun:04:00"
  db_backup_window           = "02:00-03:00"
  db_auto_minor_version_upgrade = true

  # ---------------------------------------------------------------------------
  # S3 Configuration
  # ---------------------------------------------------------------------------
  s3_bucket_prefix = "gitops-platform-prod"

  # Lifecycle rules - extended retention for compliance
  s3_lifecycle_rules = {
    logs = {
      enabled                       = true
      expiration_days               = 2555  # 7 years for compliance
      noncurrent_version_expiration = 365
      transition_to_ia_days         = 30
      transition_to_glacier_days    = 90
      transition_to_deep_archive_days = 365
    }
    artifacts = {
      enabled                       = true
      expiration_days               = 365
      noncurrent_version_expiration = 90
      transition_to_ia_days         = 30
      transition_to_glacier_days    = 90
    }
    backups = {
      enabled                       = true
      expiration_days               = 2555  # 7 years
      noncurrent_version_expiration = 365
      transition_to_ia_days         = 30
      transition_to_glacier_days    = 90
      transition_to_deep_archive_days = 365
    }
    audit = {
      enabled                        = true
      expiration_days                = 2555  # 7 years for compliance
      noncurrent_version_expiration  = 365
      transition_to_glacier_days     = 90
      transition_to_deep_archive_days = 365
    }
  }

  s3_versioning_enabled = true

  # Object Lock for compliance (WORM)
  enable_object_lock      = true
  object_lock_mode        = "GOVERNANCE"
  object_lock_retain_days = 365

  # Cross-region replication for DR
  enable_cross_region_replication = true
  replication_destination_region  = "us-east-1"

  # Access logging
  enable_access_logging = true

  # ---------------------------------------------------------------------------
  # IAM Configuration
  # ---------------------------------------------------------------------------
  create_admin_role     = true
  create_developer_role = true
  create_readonly_role  = true
  create_cicd_role      = true
  create_emergency_role = true  # Break-glass access

  # Service accounts for Kubernetes
  create_service_accounts = true
  service_accounts = [
    "cert-manager",
    "external-dns",
    "cluster-autoscaler",
    "aws-load-balancer-controller",
    "external-secrets",
    "velero",
    "prometheus",
    "fluent-bit",
  ]

  # MFA required for production access
  require_mfa = true

  # Session duration
  max_session_duration = 3600  # 1 hour for production

  # ---------------------------------------------------------------------------
  # Monitoring Configuration
  # ---------------------------------------------------------------------------
  enable_cloudwatch_logs        = true
  cloudwatch_log_retention_days = 365  # 1 year retention

  # CloudWatch Alarms - comprehensive alerting
  enable_cpu_alarm       = true
  enable_memory_alarm    = true
  enable_disk_alarm      = true
  enable_network_alarm   = true
  enable_latency_alarm   = true
  enable_error_rate_alarm = true

  cpu_alarm_threshold        = 70
  memory_alarm_threshold     = 70
  disk_alarm_threshold       = 70
  latency_alarm_threshold_ms = 500
  error_rate_alarm_threshold = 1

  # SNS topics for different severity levels
  create_sns_topic = true
  sns_topics = {
    critical = "platform-team-critical@example.com"
    warning  = "platform-team-warning@example.com"
    info     = "platform-team-info@example.com"
  }

  # PagerDuty integration
  enable_pagerduty_integration = true
  pagerduty_service_key        = ""  # Set via environment variable

  # Datadog integration
  enable_datadog_integration = true

  # ---------------------------------------------------------------------------
  # Security Configuration
  # ---------------------------------------------------------------------------
  enable_encryption       = true
  kms_key_deletion_window = 30  # Maximum protection

  # Customer managed KMS keys
  create_kms_keys = true
  kms_keys = [
    "rds",
    "s3",
    "eks",
    "secrets",
    "logs",
  ]

  # Security groups - strict production rules
  allowed_cidr_blocks = []  # No direct access - use VPN/bastion

  # Enable AWS Config
  enable_aws_config = true

  # Enable GuardDuty
  enable_guardduty = true

  # Enable Security Hub
  enable_security_hub = true

  # Enable Macie for S3 data discovery
  enable_macie = true

  # Enable Inspector for vulnerability scanning
  enable_inspector = true

  # WAF configuration
  enable_waf = true
  waf_rules = [
    "AWSManagedRulesCommonRuleSet",
    "AWSManagedRulesKnownBadInputsRuleSet",
    "AWSManagedRulesSQLiRuleSet",
    "AWSManagedRulesLinuxRuleSet",
  ]

  # Shield Advanced for DDoS protection
  enable_shield_advanced = true

  # ---------------------------------------------------------------------------
  # Backup Configuration
  # ---------------------------------------------------------------------------
  enable_aws_backup       = true
  backup_retention_days   = 365  # 1 year retention
  backup_schedule         = "cron(0 2 ? * * *)"  # Daily at 2 AM UTC

  # Cross-region backup
  enable_cross_region_backup = true
  backup_destination_region  = "us-east-1"

  # Backup vault lock for compliance
  enable_backup_vault_lock = true
  min_retention_days       = 7
  max_retention_days       = 365

  # ---------------------------------------------------------------------------
  # Disaster Recovery Configuration
  # ---------------------------------------------------------------------------
  enable_dr               = true
  dr_region               = "us-east-1"
  rpo_hours               = 1   # Recovery Point Objective
  rto_hours               = 4   # Recovery Time Objective

  # Pilot light DR setup
  enable_pilot_light_dr   = true

  # ---------------------------------------------------------------------------
  # Cost Optimization
  # ---------------------------------------------------------------------------
  enable_spot_instances = true  # Only for spot node group
  spot_max_price        = ""    # Use on-demand price as max

  # Reserved capacity
  use_reserved_instances = true

  # Savings Plans
  enable_savings_plans = true

  # ---------------------------------------------------------------------------
  # Compliance Configuration
  # ---------------------------------------------------------------------------
  compliance_frameworks = ["SOC2", "HIPAA", "PCI-DSS"]

  # Enable CloudTrail for audit
  enable_cloudtrail     = true
  cloudtrail_s3_bucket  = "gitops-platform-prod-audit-logs"

  # Enable Config Rules
  enable_config_rules = true
  config_rules = [
    "encrypted-volumes",
    "rds-storage-encrypted",
    "s3-bucket-server-side-encryption-enabled",
    "cloudtrail-enabled",
    "multi-region-cloudtrail-enabled",
    "guardduty-enabled-centralized",
  ]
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
    vpc_id              = "vpc-mock-prod-12345"
    private_subnet_ids  = ["subnet-mock-1", "subnet-mock-2", "subnet-mock-3"]
    public_subnet_ids   = ["subnet-mock-4", "subnet-mock-5", "subnet-mock-6"]
    database_subnet_ids = ["subnet-mock-7", "subnet-mock-8", "subnet-mock-9"]
    nat_gateway_ids     = ["nat-mock-1", "nat-mock-2", "nat-mock-3"]
    vpc_endpoint_ids    = {}
  }

  mock_outputs_allowed_terraform_commands = ["validate", "plan"]
}

# -----------------------------------------------------------------------------
# EKS Module
# -----------------------------------------------------------------------------
dependency "eks" {
  config_path = "../../modules/eks"

  mock_outputs = {
    cluster_id                         = "gitops-platform-prod"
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
    db_instance_endpoint         = "mock-db.123456789012.us-west-2.rds.amazonaws.com:5432"
    db_instance_id               = "gitops-platform-prod-db"
    db_security_group_id         = "sg-mock-rds-12345"
    db_subnet_group_name         = "mock-db-subnet-group"
    read_replica_endpoints       = ["mock-replica-1.rds.amazonaws.com:5432", "mock-replica-2.rds.amazonaws.com:5432"]
    cross_region_replica_endpoint = "mock-dr-replica.us-east-1.rds.amazonaws.com:5432"
  }

  mock_outputs_allowed_terraform_commands = ["validate", "plan"]
}

# -----------------------------------------------------------------------------
# S3 Module
# -----------------------------------------------------------------------------
dependency "s3" {
  config_path = "../../modules/s3"

  mock_outputs = {
    bucket_id          = "gitops-platform-prod-artifacts"
    bucket_arn         = "arn:aws:s3:::gitops-platform-prod-artifacts"
    bucket_domain_name = "gitops-platform-prod-artifacts.s3.amazonaws.com"
    logs_bucket_id     = "gitops-platform-prod-logs"
    backups_bucket_id  = "gitops-platform-prod-backups"
    audit_bucket_id    = "gitops-platform-prod-audit"
  }

  mock_outputs_allowed_terraform_commands = ["validate", "plan"]
}

# -----------------------------------------------------------------------------
# IAM Module
# -----------------------------------------------------------------------------
dependency "iam" {
  config_path = "../../modules/iam"

  mock_outputs = {
    admin_role_arn     = "arn:aws:iam::123456789012:role/gitops-prod-admin"
    developer_role_arn = "arn:aws:iam::123456789012:role/gitops-prod-developer"
    readonly_role_arn  = "arn:aws:iam::123456789012:role/gitops-prod-readonly"
    cicd_role_arn      = "arn:aws:iam::123456789012:role/gitops-prod-cicd"
    emergency_role_arn = "arn:aws:iam::123456789012:role/gitops-prod-emergency"
  }

  mock_outputs_allowed_terraform_commands = ["validate", "plan"]
}

# -----------------------------------------------------------------------------
# KMS Module (Production Only)
# -----------------------------------------------------------------------------
dependency "kms" {
  config_path = "../../modules/kms"

  mock_outputs = {
    rds_key_arn     = "arn:aws:kms:us-west-2:123456789012:key/mock-rds-key"
    s3_key_arn      = "arn:aws:kms:us-west-2:123456789012:key/mock-s3-key"
    eks_key_arn     = "arn:aws:kms:us-west-2:123456789012:key/mock-eks-key"
    secrets_key_arn = "arn:aws:kms:us-west-2:123456789012:key/mock-secrets-key"
    logs_key_arn    = "arn:aws:kms:us-west-2:123456789012:key/mock-logs-key"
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

    variable "kms_keys" {
      description = "KMS key ARNs from KMS module"
      type        = map(string)
      default     = {}
    }
  EOF
}

# =============================================================================
# Hooks for Production Environment
# =============================================================================

terraform {
  before_hook "production_warning" {
    commands = ["apply", "destroy"]
    execute  = ["echo", "WARNING: You are about to modify PRODUCTION infrastructure!"]
  }

  before_hook "require_approval" {
    commands = ["apply"]
    execute  = ["echo", "Ensure this change has been approved through the change management process."]
  }

  after_hook "notify_production_deploy" {
    commands     = ["apply"]
    execute      = ["echo", "Production deployment completed - notify stakeholders and update runbook."]
    run_on_error = false
  }

  # Prevent accidental destruction
  before_hook "prevent_destroy_warning" {
    commands = ["destroy"]
    execute  = ["echo", "CRITICAL: Production destroy requested. This requires explicit approval."]
  }
}

# =============================================================================
# Prevent Destroy
# =============================================================================
# Add extra protection for production resources.
# =============================================================================

prevent_destroy = true
