################################################################################
# IAM Module - Production Grade
# Supports IRSA, GitHub Actions OIDC, and service-specific roles
################################################################################

locals {
  # Extract OIDC provider ID from URL for use in trust policies
  oidc_provider_id = var.oidc_provider_url != null ? replace(var.oidc_provider_url, "https://", "") : null

  # GitHub OIDC provider
  github_oidc_provider_url = "token.actions.githubusercontent.com"
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}
data "aws_partition" "current" {}

################################################################################
# IRSA Role (IAM Role for Service Accounts)
################################################################################

resource "aws_iam_role" "irsa" {
  count = var.create_irsa_role ? 1 : 0

  name                 = var.role_name
  description          = var.role_description
  path                 = var.role_path
  max_session_duration = var.max_session_duration
  permissions_boundary = var.permissions_boundary_arn

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Federated = var.oidc_provider_arn
        }
        Action = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = merge(
            {
              "${local.oidc_provider_id}:aud" = "sts.amazonaws.com"
            },
            var.service_account_name != null ? {
              "${local.oidc_provider_id}:sub" = "system:serviceaccount:${var.namespace}:${var.service_account_name}"
            } : {}
          )
          StringLike = var.service_account_name == null && var.namespace != null ? {
            "${local.oidc_provider_id}:sub" = "system:serviceaccount:${var.namespace}:*"
          } : {}
        }
      }
    ]
  })

  tags = merge(
    var.tags,
    {
      Name        = var.role_name
      Environment = var.environment
      ManagedBy   = "terraform"
      Purpose     = "IRSA"
    }
  )
}

################################################################################
# Multiple IRSA Roles (using for_each pattern)
################################################################################

resource "aws_iam_role" "irsa_multiple" {
  for_each = var.irsa_roles

  name                 = each.value.role_name
  description          = lookup(each.value, "description", "IRSA role for ${each.key}")
  path                 = lookup(each.value, "path", "/")
  max_session_duration = lookup(each.value, "max_session_duration", 3600)
  permissions_boundary = lookup(each.value, "permissions_boundary_arn", null)

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Federated = var.oidc_provider_arn
        }
        Action = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "${local.oidc_provider_id}:aud" = "sts.amazonaws.com"
            "${local.oidc_provider_id}:sub" = "system:serviceaccount:${each.value.namespace}:${each.value.service_account_name}"
          }
        }
      }
    ]
  })

  tags = merge(
    var.tags,
    {
      Name              = each.value.role_name
      Environment       = var.environment
      ManagedBy         = "terraform"
      Purpose           = "IRSA"
      Namespace         = each.value.namespace
      ServiceAccount    = each.value.service_account_name
    }
  )
}

# Attach managed policies to multiple IRSA roles
resource "aws_iam_role_policy_attachment" "irsa_multiple_managed" {
  for_each = {
    for item in flatten([
      for role_key, role in var.irsa_roles : [
        for policy_arn in lookup(role, "policy_arns", []) : {
          role_key   = role_key
          policy_arn = policy_arn
        }
      ]
    ]) : "${item.role_key}-${item.policy_arn}" => item
  }

  role       = aws_iam_role.irsa_multiple[each.value.role_key].name
  policy_arn = each.value.policy_arn
}

# Attach inline policies to multiple IRSA roles
resource "aws_iam_role_policy" "irsa_multiple_inline" {
  for_each = {
    for role_key, role in var.irsa_roles : role_key => role
    if lookup(role, "inline_policy", null) != null
  }

  name   = "${each.value.role_name}-inline-policy"
  role   = aws_iam_role.irsa_multiple[each.key].id
  policy = each.value.inline_policy
}

################################################################################
# GitHub Actions OIDC Role
################################################################################

resource "aws_iam_role" "github_actions" {
  count = var.create_github_actions_role ? 1 : 0

  name                 = var.github_actions_role_name
  description          = "IAM role for GitHub Actions OIDC federation"
  path                 = var.role_path
  max_session_duration = var.max_session_duration
  permissions_boundary = var.permissions_boundary_arn

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Federated = var.github_oidc_provider_arn != null ? var.github_oidc_provider_arn : "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:oidc-provider/${local.github_oidc_provider_url}"
        }
        Action = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "${local.github_oidc_provider_url}:aud" = "sts.amazonaws.com"
          }
          StringLike = {
            "${local.github_oidc_provider_url}:sub" = var.github_repo != null ? (
              var.github_branch_pattern != null ?
              "repo:${var.github_org}/${var.github_repo}:ref:refs/heads/${var.github_branch_pattern}" :
              "repo:${var.github_org}/${var.github_repo}:*"
            ) : "repo:${var.github_org}/*:*"
          }
        }
      }
    ]
  })

  tags = merge(
    var.tags,
    {
      Name        = var.github_actions_role_name
      Environment = var.environment
      ManagedBy   = "terraform"
      Purpose     = "GitHubActionsOIDC"
      GitHubOrg   = var.github_org
      GitHubRepo  = coalesce(var.github_repo, "*")
    }
  )
}

################################################################################
# GitHub OIDC Provider (optional - create if not exists)
################################################################################

resource "aws_iam_openid_connect_provider" "github" {
  count = var.create_github_oidc_provider ? 1 : 0

  url             = "https://${local.github_oidc_provider_url}"
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = var.github_oidc_thumbprints

  tags = merge(
    var.tags,
    {
      Name      = "github-actions-oidc"
      ManagedBy = "terraform"
    }
  )
}

################################################################################
# Managed Policy Attachments
################################################################################

resource "aws_iam_role_policy_attachment" "irsa_managed" {
  for_each = var.create_irsa_role ? toset(var.policy_arns) : []

  role       = aws_iam_role.irsa[0].name
  policy_arn = each.value
}

resource "aws_iam_role_policy_attachment" "github_actions_managed" {
  for_each = var.create_github_actions_role ? toset(var.github_actions_policy_arns) : []

  role       = aws_iam_role.github_actions[0].name
  policy_arn = each.value
}

################################################################################
# Inline Policy Attachments
################################################################################

resource "aws_iam_role_policy" "irsa_inline" {
  count = var.create_irsa_role && var.inline_policy != null ? 1 : 0

  name   = "${var.role_name}-inline-policy"
  role   = aws_iam_role.irsa[0].id
  policy = var.inline_policy
}

resource "aws_iam_role_policy" "github_actions_inline" {
  count = var.create_github_actions_role && var.github_actions_inline_policy != null ? 1 : 0

  name   = "${var.github_actions_role_name}-inline-policy"
  role   = aws_iam_role.github_actions[0].id
  policy = var.github_actions_inline_policy
}

################################################################################
# Least-Privilege Policy Documents (Data Sources)
################################################################################

# S3 Read-Only Access Policy
data "aws_iam_policy_document" "s3_read_only" {
  statement {
    sid    = "S3ReadOnlyAccess"
    effect = "Allow"
    actions = [
      "s3:GetObject",
      "s3:GetObjectVersion",
      "s3:GetObjectTagging",
      "s3:ListBucket",
      "s3:GetBucketLocation"
    ]
    resources = var.s3_bucket_arns
  }
}

# S3 Read-Write Access Policy
data "aws_iam_policy_document" "s3_read_write" {
  statement {
    sid    = "S3ReadWriteAccess"
    effect = "Allow"
    actions = [
      "s3:GetObject",
      "s3:GetObjectVersion",
      "s3:GetObjectTagging",
      "s3:PutObject",
      "s3:PutObjectTagging",
      "s3:DeleteObject",
      "s3:DeleteObjectVersion",
      "s3:ListBucket",
      "s3:GetBucketLocation"
    ]
    resources = var.s3_bucket_arns
  }
}

# Secrets Manager Read Access Policy
data "aws_iam_policy_document" "secrets_manager_read" {
  statement {
    sid    = "SecretsManagerReadAccess"
    effect = "Allow"
    actions = [
      "secretsmanager:GetSecretValue",
      "secretsmanager:DescribeSecret",
      "secretsmanager:ListSecretVersionIds"
    ]
    resources = var.secrets_manager_arns
  }

  dynamic "statement" {
    for_each = var.kms_key_arns != null ? [1] : []

    content {
      sid    = "KMSDecryptAccess"
      effect = "Allow"
      actions = [
        "kms:Decrypt",
        "kms:DescribeKey"
      ]
      resources = var.kms_key_arns
    }
  }
}

# SSM Parameter Store Read Access Policy
data "aws_iam_policy_document" "ssm_parameter_read" {
  statement {
    sid    = "SSMParameterReadAccess"
    effect = "Allow"
    actions = [
      "ssm:GetParameter",
      "ssm:GetParameters",
      "ssm:GetParametersByPath",
      "ssm:DescribeParameters"
    ]
    resources = var.ssm_parameter_arns
  }

  dynamic "statement" {
    for_each = var.kms_key_arns != null ? [1] : []

    content {
      sid    = "KMSDecryptAccess"
      effect = "Allow"
      actions = [
        "kms:Decrypt",
        "kms:DescribeKey"
      ]
      resources = var.kms_key_arns
    }
  }
}

# DynamoDB Access Policy
data "aws_iam_policy_document" "dynamodb_access" {
  statement {
    sid    = "DynamoDBAccess"
    effect = "Allow"
    actions = [
      "dynamodb:GetItem",
      "dynamodb:PutItem",
      "dynamodb:UpdateItem",
      "dynamodb:DeleteItem",
      "dynamodb:Query",
      "dynamodb:Scan",
      "dynamodb:BatchGetItem",
      "dynamodb:BatchWriteItem",
      "dynamodb:DescribeTable"
    ]
    resources = var.dynamodb_table_arns
  }
}

# SQS Access Policy
data "aws_iam_policy_document" "sqs_access" {
  statement {
    sid    = "SQSAccess"
    effect = "Allow"
    actions = [
      "sqs:SendMessage",
      "sqs:ReceiveMessage",
      "sqs:DeleteMessage",
      "sqs:GetQueueAttributes",
      "sqs:GetQueueUrl"
    ]
    resources = var.sqs_queue_arns
  }
}

# ECR Access Policy
data "aws_iam_policy_document" "ecr_access" {
  statement {
    sid    = "ECRAuthToken"
    effect = "Allow"
    actions = [
      "ecr:GetAuthorizationToken"
    ]
    resources = ["*"]
  }

  statement {
    sid    = "ECRPullPush"
    effect = "Allow"
    actions = [
      "ecr:GetDownloadUrlForLayer",
      "ecr:BatchGetImage",
      "ecr:BatchCheckLayerAvailability",
      "ecr:PutImage",
      "ecr:InitiateLayerUpload",
      "ecr:UploadLayerPart",
      "ecr:CompleteLayerUpload",
      "ecr:DescribeRepositories",
      "ecr:DescribeImages",
      "ecr:ListImages"
    ]
    resources = var.ecr_repository_arns
  }
}

################################################################################
# Service-Specific IAM Policies (Created as managed policies)
################################################################################

resource "aws_iam_policy" "s3_read_only" {
  count = var.create_s3_read_only_policy ? 1 : 0

  name        = "${var.policy_name_prefix}-s3-read-only"
  description = "S3 read-only access policy"
  path        = var.policy_path
  policy      = data.aws_iam_policy_document.s3_read_only.json

  tags = merge(
    var.tags,
    {
      Name      = "${var.policy_name_prefix}-s3-read-only"
      ManagedBy = "terraform"
    }
  )
}

resource "aws_iam_policy" "s3_read_write" {
  count = var.create_s3_read_write_policy ? 1 : 0

  name        = "${var.policy_name_prefix}-s3-read-write"
  description = "S3 read-write access policy"
  path        = var.policy_path
  policy      = data.aws_iam_policy_document.s3_read_write.json

  tags = merge(
    var.tags,
    {
      Name      = "${var.policy_name_prefix}-s3-read-write"
      ManagedBy = "terraform"
    }
  )
}

resource "aws_iam_policy" "secrets_manager_read" {
  count = var.create_secrets_manager_policy ? 1 : 0

  name        = "${var.policy_name_prefix}-secrets-manager-read"
  description = "Secrets Manager read access policy"
  path        = var.policy_path
  policy      = data.aws_iam_policy_document.secrets_manager_read.json

  tags = merge(
    var.tags,
    {
      Name      = "${var.policy_name_prefix}-secrets-manager-read"
      ManagedBy = "terraform"
    }
  )
}

resource "aws_iam_policy" "ssm_parameter_read" {
  count = var.create_ssm_parameter_policy ? 1 : 0

  name        = "${var.policy_name_prefix}-ssm-parameter-read"
  description = "SSM Parameter Store read access policy"
  path        = var.policy_path
  policy      = data.aws_iam_policy_document.ssm_parameter_read.json

  tags = merge(
    var.tags,
    {
      Name      = "${var.policy_name_prefix}-ssm-parameter-read"
      ManagedBy = "terraform"
    }
  )
}

resource "aws_iam_policy" "dynamodb_access" {
  count = var.create_dynamodb_policy ? 1 : 0

  name        = "${var.policy_name_prefix}-dynamodb-access"
  description = "DynamoDB access policy"
  path        = var.policy_path
  policy      = data.aws_iam_policy_document.dynamodb_access.json

  tags = merge(
    var.tags,
    {
      Name      = "${var.policy_name_prefix}-dynamodb-access"
      ManagedBy = "terraform"
    }
  )
}

resource "aws_iam_policy" "sqs_access" {
  count = var.create_sqs_policy ? 1 : 0

  name        = "${var.policy_name_prefix}-sqs-access"
  description = "SQS access policy"
  path        = var.policy_path
  policy      = data.aws_iam_policy_document.sqs_access.json

  tags = merge(
    var.tags,
    {
      Name      = "${var.policy_name_prefix}-sqs-access"
      ManagedBy = "terraform"
    }
  )
}

resource "aws_iam_policy" "ecr_access" {
  count = var.create_ecr_policy ? 1 : 0

  name        = "${var.policy_name_prefix}-ecr-access"
  description = "ECR access policy"
  path        = var.policy_path
  policy      = data.aws_iam_policy_document.ecr_access.json

  tags = merge(
    var.tags,
    {
      Name      = "${var.policy_name_prefix}-ecr-access"
      ManagedBy = "terraform"
    }
  )
}
