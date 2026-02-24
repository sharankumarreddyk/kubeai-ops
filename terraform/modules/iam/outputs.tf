################################################################################
# IAM Module Outputs
################################################################################

#------------------------------------------------------------------------------
# Single IRSA Role Outputs
#------------------------------------------------------------------------------

output "role_arn" {
  description = "ARN of the IRSA IAM role"
  value       = var.create_irsa_role ? aws_iam_role.irsa[0].arn : null
}

output "role_name" {
  description = "Name of the IRSA IAM role"
  value       = var.create_irsa_role ? aws_iam_role.irsa[0].name : null
}

output "role_id" {
  description = "ID of the IRSA IAM role"
  value       = var.create_irsa_role ? aws_iam_role.irsa[0].id : null
}

output "role_unique_id" {
  description = "Unique ID of the IRSA IAM role"
  value       = var.create_irsa_role ? aws_iam_role.irsa[0].unique_id : null
}

#------------------------------------------------------------------------------
# Multiple IRSA Roles Outputs
#------------------------------------------------------------------------------

output "irsa_roles" {
  description = "Map of IRSA role details"
  value = {
    for key, role in aws_iam_role.irsa_multiple : key => {
      arn       = role.arn
      name      = role.name
      id        = role.id
      unique_id = role.unique_id
    }
  }
}

output "irsa_role_arns" {
  description = "Map of IRSA role ARNs"
  value = {
    for key, role in aws_iam_role.irsa_multiple : key => role.arn
  }
}

output "irsa_role_names" {
  description = "Map of IRSA role names"
  value = {
    for key, role in aws_iam_role.irsa_multiple : key => role.name
  }
}

#------------------------------------------------------------------------------
# GitHub Actions Role Outputs
#------------------------------------------------------------------------------

output "github_actions_role_arn" {
  description = "ARN of the GitHub Actions IAM role"
  value       = var.create_github_actions_role ? aws_iam_role.github_actions[0].arn : null
}

output "github_actions_role_name" {
  description = "Name of the GitHub Actions IAM role"
  value       = var.create_github_actions_role ? aws_iam_role.github_actions[0].name : null
}

output "github_actions_role_id" {
  description = "ID of the GitHub Actions IAM role"
  value       = var.create_github_actions_role ? aws_iam_role.github_actions[0].id : null
}

#------------------------------------------------------------------------------
# GitHub OIDC Provider Outputs
#------------------------------------------------------------------------------

output "github_oidc_provider_arn" {
  description = "ARN of the GitHub OIDC provider"
  value       = var.create_github_oidc_provider ? aws_iam_openid_connect_provider.github[0].arn : null
}

output "github_oidc_provider_url" {
  description = "URL of the GitHub OIDC provider"
  value       = var.create_github_oidc_provider ? aws_iam_openid_connect_provider.github[0].url : null
}

#------------------------------------------------------------------------------
# Policy ARN Outputs
#------------------------------------------------------------------------------

output "s3_read_only_policy_arn" {
  description = "ARN of the S3 read-only policy"
  value       = var.create_s3_read_only_policy ? aws_iam_policy.s3_read_only[0].arn : null
}

output "s3_read_write_policy_arn" {
  description = "ARN of the S3 read-write policy"
  value       = var.create_s3_read_write_policy ? aws_iam_policy.s3_read_write[0].arn : null
}

output "secrets_manager_read_policy_arn" {
  description = "ARN of the Secrets Manager read policy"
  value       = var.create_secrets_manager_policy ? aws_iam_policy.secrets_manager_read[0].arn : null
}

output "ssm_parameter_read_policy_arn" {
  description = "ARN of the SSM Parameter Store read policy"
  value       = var.create_ssm_parameter_policy ? aws_iam_policy.ssm_parameter_read[0].arn : null
}

output "dynamodb_access_policy_arn" {
  description = "ARN of the DynamoDB access policy"
  value       = var.create_dynamodb_policy ? aws_iam_policy.dynamodb_access[0].arn : null
}

output "sqs_access_policy_arn" {
  description = "ARN of the SQS access policy"
  value       = var.create_sqs_policy ? aws_iam_policy.sqs_access[0].arn : null
}

output "ecr_access_policy_arn" {
  description = "ARN of the ECR access policy"
  value       = var.create_ecr_policy ? aws_iam_policy.ecr_access[0].arn : null
}

#------------------------------------------------------------------------------
# Policy Document Outputs (for use with other modules)
#------------------------------------------------------------------------------

output "s3_read_only_policy_json" {
  description = "JSON of the S3 read-only policy document"
  value       = data.aws_iam_policy_document.s3_read_only.json
}

output "s3_read_write_policy_json" {
  description = "JSON of the S3 read-write policy document"
  value       = data.aws_iam_policy_document.s3_read_write.json
}

output "secrets_manager_read_policy_json" {
  description = "JSON of the Secrets Manager read policy document"
  value       = data.aws_iam_policy_document.secrets_manager_read.json
}

output "ssm_parameter_read_policy_json" {
  description = "JSON of the SSM Parameter Store read policy document"
  value       = data.aws_iam_policy_document.ssm_parameter_read.json
}

output "dynamodb_access_policy_json" {
  description = "JSON of the DynamoDB access policy document"
  value       = data.aws_iam_policy_document.dynamodb_access.json
}

output "sqs_access_policy_json" {
  description = "JSON of the SQS access policy document"
  value       = data.aws_iam_policy_document.sqs_access.json
}

output "ecr_access_policy_json" {
  description = "JSON of the ECR access policy document"
  value       = data.aws_iam_policy_document.ecr_access.json
}
