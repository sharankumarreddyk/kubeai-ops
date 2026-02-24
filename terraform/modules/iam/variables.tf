################################################################################
# IAM Module Variables
################################################################################

#------------------------------------------------------------------------------
# Common Variables
#------------------------------------------------------------------------------

variable "environment" {
  description = "Environment name (e.g., dev, staging, prod)"
  type        = string
  default     = "dev"
}

variable "tags" {
  description = "A map of tags to add to all resources"
  type        = map(string)
  default     = {}
}

variable "role_path" {
  description = "Path for IAM roles"
  type        = string
  default     = "/"
}

variable "policy_path" {
  description = "Path for IAM policies"
  type        = string
  default     = "/"
}

variable "max_session_duration" {
  description = "Maximum session duration in seconds"
  type        = number
  default     = 3600

  validation {
    condition     = var.max_session_duration >= 3600 && var.max_session_duration <= 43200
    error_message = "Maximum session duration must be between 3600 and 43200 seconds."
  }
}

variable "permissions_boundary_arn" {
  description = "ARN of the permissions boundary policy to attach to roles"
  type        = string
  default     = null
}

variable "policy_name_prefix" {
  description = "Prefix for created policy names"
  type        = string
  default     = "app"
}

#------------------------------------------------------------------------------
# OIDC Provider Configuration (for EKS IRSA)
#------------------------------------------------------------------------------

variable "oidc_provider_arn" {
  description = "ARN of the EKS OIDC provider"
  type        = string
  default     = null
}

variable "oidc_provider_url" {
  description = "URL of the EKS OIDC provider (without https://)"
  type        = string
  default     = null
}

#------------------------------------------------------------------------------
# Single IRSA Role Configuration
#------------------------------------------------------------------------------

variable "create_irsa_role" {
  description = "Whether to create a single IRSA role"
  type        = bool
  default     = false
}

variable "role_name" {
  description = "Name of the IAM role"
  type        = string
  default     = "irsa-role"
}

variable "role_description" {
  description = "Description of the IAM role"
  type        = string
  default     = "IAM Role for Service Account"
}

variable "namespace" {
  description = "Kubernetes namespace for the service account"
  type        = string
  default     = null
}

variable "service_account_name" {
  description = "Kubernetes service account name"
  type        = string
  default     = null
}

variable "policy_arns" {
  description = "List of managed policy ARNs to attach to the IRSA role"
  type        = list(string)
  default     = []
}

variable "inline_policy" {
  description = "JSON inline policy document to attach to the IRSA role"
  type        = string
  default     = null
}

#------------------------------------------------------------------------------
# Multiple IRSA Roles Configuration (for_each pattern)
#------------------------------------------------------------------------------

variable "irsa_roles" {
  description = "Map of IRSA roles to create"
  type = map(object({
    role_name                = string
    description              = optional(string)
    namespace                = string
    service_account_name     = string
    path                     = optional(string)
    max_session_duration     = optional(number)
    permissions_boundary_arn = optional(string)
    policy_arns              = optional(list(string))
    inline_policy            = optional(string)
  }))
  default = {}
}

#------------------------------------------------------------------------------
# GitHub Actions OIDC Configuration
#------------------------------------------------------------------------------

variable "create_github_actions_role" {
  description = "Whether to create a GitHub Actions OIDC role"
  type        = bool
  default     = false
}

variable "create_github_oidc_provider" {
  description = "Whether to create the GitHub OIDC provider (set to false if it already exists)"
  type        = bool
  default     = false
}

variable "github_oidc_provider_arn" {
  description = "ARN of an existing GitHub OIDC provider (if not creating one)"
  type        = string
  default     = null
}

variable "github_oidc_thumbprints" {
  description = "List of GitHub OIDC thumbprints"
  type        = list(string)
  default     = ["6938fd4d98bab03faadb97b34396831e3780aea1"]
}

variable "github_actions_role_name" {
  description = "Name of the GitHub Actions IAM role"
  type        = string
  default     = "github-actions-role"
}

variable "github_org" {
  description = "GitHub organization name"
  type        = string
  default     = null
}

variable "github_repo" {
  description = "GitHub repository name (optional - if not set, allows all repos in the org)"
  type        = string
  default     = null
}

variable "github_branch_pattern" {
  description = "GitHub branch pattern to restrict access (e.g., 'main', 'release/*')"
  type        = string
  default     = null
}

variable "github_actions_policy_arns" {
  description = "List of managed policy ARNs to attach to the GitHub Actions role"
  type        = list(string)
  default     = []
}

variable "github_actions_inline_policy" {
  description = "JSON inline policy document to attach to the GitHub Actions role"
  type        = string
  default     = null
}

#------------------------------------------------------------------------------
# Resource ARNs for Policy Documents
#------------------------------------------------------------------------------

variable "s3_bucket_arns" {
  description = "List of S3 bucket ARNs for policy documents (include both bucket and object ARNs)"
  type        = list(string)
  default     = ["arn:aws:s3:::*", "arn:aws:s3:::*/*"]
}

variable "secrets_manager_arns" {
  description = "List of Secrets Manager secret ARNs for policy documents"
  type        = list(string)
  default     = ["arn:aws:secretsmanager:*:*:secret:*"]
}

variable "ssm_parameter_arns" {
  description = "List of SSM Parameter Store ARNs for policy documents"
  type        = list(string)
  default     = ["arn:aws:ssm:*:*:parameter/*"]
}

variable "kms_key_arns" {
  description = "List of KMS key ARNs for decryption"
  type        = list(string)
  default     = null
}

variable "dynamodb_table_arns" {
  description = "List of DynamoDB table ARNs for policy documents"
  type        = list(string)
  default     = ["arn:aws:dynamodb:*:*:table/*"]
}

variable "sqs_queue_arns" {
  description = "List of SQS queue ARNs for policy documents"
  type        = list(string)
  default     = ["arn:aws:sqs:*:*:*"]
}

variable "ecr_repository_arns" {
  description = "List of ECR repository ARNs for policy documents"
  type        = list(string)
  default     = ["arn:aws:ecr:*:*:repository/*"]
}

#------------------------------------------------------------------------------
# Policy Creation Flags
#------------------------------------------------------------------------------

variable "create_s3_read_only_policy" {
  description = "Whether to create S3 read-only policy"
  type        = bool
  default     = false
}

variable "create_s3_read_write_policy" {
  description = "Whether to create S3 read-write policy"
  type        = bool
  default     = false
}

variable "create_secrets_manager_policy" {
  description = "Whether to create Secrets Manager read policy"
  type        = bool
  default     = false
}

variable "create_ssm_parameter_policy" {
  description = "Whether to create SSM Parameter Store read policy"
  type        = bool
  default     = false
}

variable "create_dynamodb_policy" {
  description = "Whether to create DynamoDB access policy"
  type        = bool
  default     = false
}

variable "create_sqs_policy" {
  description = "Whether to create SQS access policy"
  type        = bool
  default     = false
}

variable "create_ecr_policy" {
  description = "Whether to create ECR access policy"
  type        = bool
  default     = false
}
