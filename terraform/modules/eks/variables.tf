################################################################################
# General Variables
################################################################################

variable "cluster_name" {
  description = "Name of the EKS cluster"
  type        = string

  validation {
    condition     = length(var.cluster_name) > 0 && length(var.cluster_name) <= 100
    error_message = "Cluster name must be between 1 and 100 characters."
  }

  validation {
    condition     = can(regex("^[a-zA-Z][a-zA-Z0-9-]*$", var.cluster_name))
    error_message = "Cluster name must start with a letter and can only contain letters, numbers, and hyphens."
  }
}

variable "cluster_version" {
  description = "Kubernetes version to use for the EKS cluster"
  type        = string
  default     = "1.29"

  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+$", var.cluster_version))
    error_message = "Cluster version must be in the format 'X.Y' (e.g., '1.29')."
  }
}

variable "vpc_id" {
  description = "ID of the VPC where the cluster and nodes will be deployed"
  type        = string

  validation {
    condition     = can(regex("^vpc-[a-f0-9]+$", var.vpc_id))
    error_message = "VPC ID must be a valid VPC identifier (vpc-xxxxxxxx)."
  }
}

variable "subnet_ids" {
  description = "List of subnet IDs for the EKS cluster (must be in at least 2 AZs)"
  type        = list(string)

  validation {
    condition     = length(var.subnet_ids) >= 2
    error_message = "At least 2 subnet IDs are required for high availability."
  }
}

variable "node_group_subnet_ids" {
  description = "List of subnet IDs for the EKS node groups. Defaults to subnet_ids if not specified."
  type        = list(string)
  default     = null
}

variable "tags" {
  description = "A map of tags to add to all resources"
  type        = map(string)
  default     = {}
}

################################################################################
# Cluster Configuration
################################################################################

variable "cluster_endpoint_private_access" {
  description = "Whether the Amazon EKS private API server endpoint is enabled"
  type        = bool
  default     = true
}

variable "cluster_endpoint_public_access" {
  description = "Whether the Amazon EKS public API server endpoint is enabled"
  type        = bool
  default     = true
}

variable "cluster_endpoint_public_access_cidrs" {
  description = "List of CIDR blocks that can access the Amazon EKS public API server endpoint"
  type        = list(string)
  default     = ["0.0.0.0/0"]

  validation {
    condition     = alltrue([for cidr in var.cluster_endpoint_public_access_cidrs : can(cidrhost(cidr, 0))])
    error_message = "All values must be valid CIDR blocks."
  }
}

variable "cluster_service_ipv4_cidr" {
  description = "The CIDR block to assign Kubernetes service IP addresses from"
  type        = string
  default     = null

  validation {
    condition     = var.cluster_service_ipv4_cidr == null || can(cidrhost(var.cluster_service_ipv4_cidr, 0))
    error_message = "Must be a valid CIDR block."
  }
}

variable "cluster_ip_family" {
  description = "The IP family used to assign Kubernetes pod and service addresses (ipv4 or ipv6)"
  type        = string
  default     = "ipv4"

  validation {
    condition     = contains(["ipv4", "ipv6"], var.cluster_ip_family)
    error_message = "Must be either 'ipv4' or 'ipv6'."
  }
}

variable "cluster_enabled_log_types" {
  description = "A list of the desired control plane logging to enable"
  type        = list(string)
  default     = ["api", "audit", "authenticator", "controllerManager", "scheduler"]

  validation {
    condition = alltrue([
      for log_type in var.cluster_enabled_log_types :
      contains(["api", "audit", "authenticator", "controllerManager", "scheduler"], log_type)
    ])
    error_message = "Valid log types are: api, audit, authenticator, controllerManager, scheduler."
  }
}

variable "cluster_timeouts" {
  description = "Cluster create, update, and delete timeout values"
  type = object({
    create = optional(string, "30m")
    update = optional(string, "60m")
    delete = optional(string, "15m")
  })
  default = {}
}

################################################################################
# KMS Configuration
################################################################################

variable "create_kms_key" {
  description = "Whether to create a KMS key for cluster encryption"
  type        = bool
  default     = true
}

variable "cluster_encryption_config" {
  description = "Configuration for cluster encryption. If not provided and create_kms_key is true, a new key will be created."
  type = object({
    provider_key_arn = string
    resources        = list(string)
  })
  default = null
}

variable "kms_key_deletion_window_in_days" {
  description = "Duration in days after which the key is deleted after destruction"
  type        = number
  default     = 30

  validation {
    condition     = var.kms_key_deletion_window_in_days >= 7 && var.kms_key_deletion_window_in_days <= 30
    error_message = "KMS key deletion window must be between 7 and 30 days."
  }
}

variable "kms_key_enable_rotation" {
  description = "Whether to enable automatic key rotation"
  type        = bool
  default     = true
}

################################################################################
# CloudWatch Logs Configuration
################################################################################

variable "create_cloudwatch_log_group" {
  description = "Whether to create a CloudWatch log group for cluster logging"
  type        = bool
  default     = true
}

variable "cloudwatch_log_group_retention_in_days" {
  description = "Number of days to retain log events in CloudWatch"
  type        = number
  default     = 90

  validation {
    condition = contains([
      0, 1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653
    ], var.cloudwatch_log_group_retention_in_days)
    error_message = "CloudWatch log group retention must be one of the allowed values."
  }
}

variable "cloudwatch_log_group_kms_key_id" {
  description = "KMS key ID to use for CloudWatch log group encryption. If not set and create_kms_key is true, the cluster KMS key will be used."
  type        = string
  default     = null
}

################################################################################
# Node Group Configuration
################################################################################

variable "node_groups" {
  description = "Map of EKS managed node group definitions to create"
  type = map(object({
    # Scaling
    min_size     = optional(number)
    max_size     = optional(number)
    desired_size = optional(number)

    # Instance configuration
    instance_types = optional(list(string))
    capacity_type  = optional(string) # ON_DEMAND or SPOT
    ami_type       = optional(string)

    # Disk configuration
    disk_size       = optional(number)
    disk_type       = optional(string)
    disk_iops       = optional(number)
    disk_throughput = optional(number)

    # Network
    subnet_ids                    = optional(list(string))
    associate_public_ip_address   = optional(bool)
    additional_security_group_ids = optional(list(string))

    # Kubernetes
    labels = optional(map(string))
    taints = optional(list(object({
      key    = string
      value  = optional(string)
      effect = string
    })))

    # Update configuration
    max_unavailable_percentage = optional(number)

    # Custom user data
    user_data = optional(string)

    # Tags
    tags = optional(map(string))
  }))
  default = {
    default = {
      min_size       = 1
      max_size       = 5
      desired_size   = 2
      instance_types = ["m6i.large"]
    }
  }
}

variable "default_node_group_instance_types" {
  description = "Default instance types for node groups"
  type        = list(string)
  default     = ["m6i.large", "m6a.large", "m5.large"]
}

variable "default_node_group_capacity_type" {
  description = "Default capacity type for node groups (ON_DEMAND or SPOT)"
  type        = string
  default     = "ON_DEMAND"

  validation {
    condition     = contains(["ON_DEMAND", "SPOT"], var.default_node_group_capacity_type)
    error_message = "Capacity type must be either 'ON_DEMAND' or 'SPOT'."
  }
}

variable "default_node_group_ami_type" {
  description = "Default AMI type for node groups"
  type        = string
  default     = "AL2_x86_64"

  validation {
    condition = contains([
      "AL2_x86_64", "AL2_x86_64_GPU", "AL2_ARM_64",
      "AL2023_x86_64_STANDARD", "AL2023_ARM_64_STANDARD",
      "BOTTLEROCKET_ARM_64", "BOTTLEROCKET_x86_64",
      "BOTTLEROCKET_ARM_64_NVIDIA", "BOTTLEROCKET_x86_64_NVIDIA",
      "CUSTOM", "WINDOWS_CORE_2019_x86_64", "WINDOWS_FULL_2019_x86_64",
      "WINDOWS_CORE_2022_x86_64", "WINDOWS_FULL_2022_x86_64"
    ], var.default_node_group_ami_type)
    error_message = "Invalid AMI type."
  }
}

variable "default_node_group_min_size" {
  description = "Default minimum size for node groups"
  type        = number
  default     = 1

  validation {
    condition     = var.default_node_group_min_size >= 0
    error_message = "Minimum size must be 0 or greater."
  }
}

variable "default_node_group_max_size" {
  description = "Default maximum size for node groups"
  type        = number
  default     = 5

  validation {
    condition     = var.default_node_group_max_size >= 1
    error_message = "Maximum size must be at least 1."
  }
}

variable "default_node_group_desired_size" {
  description = "Default desired size for node groups"
  type        = number
  default     = 2
}

variable "default_node_group_disk_size" {
  description = "Default disk size in GiB for node groups"
  type        = number
  default     = 100

  validation {
    condition     = var.default_node_group_disk_size >= 20
    error_message = "Disk size must be at least 20 GiB."
  }
}

variable "default_node_group_disk_type" {
  description = "Default disk type for node groups"
  type        = string
  default     = "gp3"

  validation {
    condition     = contains(["gp2", "gp3", "io1", "io2"], var.default_node_group_disk_type)
    error_message = "Disk type must be one of: gp2, gp3, io1, io2."
  }
}

variable "default_node_group_max_unavailable_percentage" {
  description = "Default maximum percentage of nodes unavailable during node group update"
  type        = number
  default     = 33

  validation {
    condition     = var.default_node_group_max_unavailable_percentage >= 1 && var.default_node_group_max_unavailable_percentage <= 100
    error_message = "Max unavailable percentage must be between 1 and 100."
  }
}

variable "default_node_group_labels" {
  description = "Default labels to apply to all node groups"
  type        = map(string)
  default     = {}
}

variable "node_disk_kms_key_id" {
  description = "KMS key ID for node disk encryption. If not set and create_kms_key is true, the cluster KMS key will be used."
  type        = string
  default     = null
}

variable "node_metadata_options" {
  description = "Metadata options for the node instances"
  type = object({
    http_tokens                 = optional(string, "required")
    http_put_response_hop_limit = optional(number, 2)
  })
  default = {}
}

variable "enable_node_detailed_monitoring" {
  description = "Whether to enable detailed monitoring for node instances"
  type        = bool
  default     = true
}

variable "enable_ssm_access" {
  description = "Whether to attach AmazonSSMManagedInstanceCore policy to node role for SSM access"
  type        = bool
  default     = true
}

variable "node_additional_policies" {
  description = "Additional IAM policy ARNs to attach to the node role"
  type        = list(string)
  default     = []
}

variable "bootstrap_extra_args" {
  description = "Extra arguments passed to the EKS bootstrap.sh script"
  type        = string
  default     = ""
}

variable "node_group_timeouts" {
  description = "Node group create, update, and delete timeout values"
  type = object({
    create = optional(string, "30m")
    update = optional(string, "60m")
    delete = optional(string, "30m")
  })
  default = {}
}

################################################################################
# Fargate Configuration
################################################################################

variable "fargate_profiles" {
  description = "Map of Fargate profile definitions to create"
  type = map(object({
    subnet_ids = optional(list(string))
    selectors = list(object({
      namespace = string
      labels    = optional(map(string))
    }))
    tags = optional(map(string))
  }))
  default = {}
}

variable "fargate_profile_timeouts" {
  description = "Fargate profile create and delete timeout values"
  type = object({
    create = optional(string, "10m")
    delete = optional(string, "10m")
  })
  default = {}
}

################################################################################
# Addon Configuration
################################################################################

variable "addon_most_recent_versions" {
  description = "Whether to use the most recent addon version"
  type        = bool
  default     = true
}

variable "addon_timeouts" {
  description = "Addon create, update, and delete timeout values"
  type = object({
    create = optional(string, "20m")
    update = optional(string, "20m")
    delete = optional(string, "40m")
  })
  default = {}
}

# VPC CNI
variable "enable_vpc_cni_addon" {
  description = "Whether to enable the VPC CNI addon"
  type        = bool
  default     = true
}

variable "vpc_cni_addon_version" {
  description = "Version of the VPC CNI addon. If not specified, the latest version will be used."
  type        = string
  default     = null
}

variable "vpc_cni_configuration_values" {
  description = "Configuration values for the VPC CNI addon (JSON string)"
  type        = string
  default     = null
}

# CoreDNS
variable "enable_coredns_addon" {
  description = "Whether to enable the CoreDNS addon"
  type        = bool
  default     = true
}

variable "coredns_addon_version" {
  description = "Version of the CoreDNS addon. If not specified, the latest version will be used."
  type        = string
  default     = null
}

variable "coredns_configuration_values" {
  description = "Configuration values for the CoreDNS addon (JSON string)"
  type        = string
  default     = null
}

# kube-proxy
variable "enable_kube_proxy_addon" {
  description = "Whether to enable the kube-proxy addon"
  type        = bool
  default     = true
}

variable "kube_proxy_addon_version" {
  description = "Version of the kube-proxy addon. If not specified, the latest version will be used."
  type        = string
  default     = null
}

variable "kube_proxy_configuration_values" {
  description = "Configuration values for the kube-proxy addon (JSON string)"
  type        = string
  default     = null
}

# EBS CSI Driver
variable "enable_ebs_csi_driver_addon" {
  description = "Whether to enable the EBS CSI driver addon"
  type        = bool
  default     = true
}

variable "ebs_csi_driver_addon_version" {
  description = "Version of the EBS CSI driver addon. If not specified, the latest version will be used."
  type        = string
  default     = null
}

variable "ebs_csi_driver_configuration_values" {
  description = "Configuration values for the EBS CSI driver addon (JSON string)"
  type        = string
  default     = null
}

variable "ebs_csi_driver_kms_key_arn" {
  description = "ARN of the KMS key to use for EBS encryption. Grants the EBS CSI driver permission to use this key."
  type        = string
  default     = null
}

# EFS CSI Driver
variable "enable_efs_csi_driver_addon" {
  description = "Whether to enable the EFS CSI driver addon"
  type        = bool
  default     = false
}

variable "efs_csi_driver_addon_version" {
  description = "Version of the EFS CSI driver addon. If not specified, the latest version will be used."
  type        = string
  default     = null
}

variable "efs_csi_driver_configuration_values" {
  description = "Configuration values for the EFS CSI driver addon (JSON string)"
  type        = string
  default     = null
}

# Pod Identity Agent
variable "enable_pod_identity_agent_addon" {
  description = "Whether to enable the EKS Pod Identity Agent addon"
  type        = bool
  default     = false
}

################################################################################
# AWS Auth ConfigMap Management
################################################################################

variable "manage_aws_auth_configmap" {
  description = "Whether to manage the aws-auth ConfigMap"
  type        = bool
  default     = false
}

variable "aws_auth_roles" {
  description = "List of role mappings to add to the aws-auth ConfigMap"
  type = list(object({
    rolearn  = string
    username = string
    groups   = list(string)
  }))
  default = []
}

variable "aws_auth_users" {
  description = "List of user mappings to add to the aws-auth ConfigMap"
  type = list(object({
    userarn  = string
    username = string
    groups   = list(string)
  }))
  default = []
}

variable "aws_auth_accounts" {
  description = "List of AWS account IDs to add to the aws-auth ConfigMap"
  type        = list(string)
  default     = []
}

################################################################################
# EKS Access Entry (for newer EKS versions)
################################################################################

variable "access_entries" {
  description = "Map of access entries to add to the cluster"
  type = map(object({
    principal_arn     = string
    kubernetes_groups = optional(list(string))
    type              = optional(string)
    user_name         = optional(string)
    policy_associations = optional(object({
      policy_arn = string
      access_scope = object({
        type       = string
        namespaces = optional(list(string))
      })
    }))
  }))
  default = {}
}
