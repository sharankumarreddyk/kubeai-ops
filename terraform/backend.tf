# =============================================================================
# Terraform S3 Backend Configuration
# =============================================================================
# This file configures the S3 backend for Terraform state storage with
# DynamoDB for state locking. This ensures safe concurrent operations
# and state persistence across team members.
#
# SETUP INSTRUCTIONS:
# 1. Create the S3 bucket and DynamoDB table before running terraform init
# 2. Replace placeholder values with your actual AWS resources
# 3. Ensure proper IAM permissions for accessing these resources
# =============================================================================

terraform {
  backend "s3" {
    # -----------------------------------------------------------------------------
    # S3 Bucket Configuration
    # -----------------------------------------------------------------------------
    # The S3 bucket must exist before running terraform init
    # Recommended naming convention: <org>-<project>-terraform-state-<account-id>
    bucket = "REPLACE_WITH_YOUR_BUCKET_NAME"  # e.g., "myorg-gitops-platform-terraform-state-123456789012"

    # State file path within the bucket
    # Using a structured path allows multiple environments/projects in one bucket
    key = "terraform.tfstate"  # Override this per environment

    # AWS Region where the S3 bucket is located
    region = "us-west-2"  # Change to your preferred region

    # -----------------------------------------------------------------------------
    # State Locking with DynamoDB
    # -----------------------------------------------------------------------------
    # DynamoDB table for state locking - prevents concurrent state modifications
    # Table must have a primary key named "LockID" of type String
    dynamodb_table = "REPLACE_WITH_YOUR_DYNAMODB_TABLE"  # e.g., "terraform-state-lock"

    # -----------------------------------------------------------------------------
    # Security Configuration
    # -----------------------------------------------------------------------------
    # Enable server-side encryption for state files at rest
    encrypt = true

    # Optional: Use a specific KMS key for encryption (recommended for production)
    # kms_key_id = "arn:aws:kms:us-west-2:123456789012:key/your-key-id"

    # -----------------------------------------------------------------------------
    # Access Configuration (Optional)
    # -----------------------------------------------------------------------------
    # Use a specific IAM role for accessing the backend
    # role_arn = "arn:aws:iam::123456789012:role/TerraformStateAccess"

    # Use a specific AWS profile
    # profile = "your-aws-profile"

    # Skip metadata API check (useful for non-AWS environments)
    # skip_metadata_api_check = true

    # -----------------------------------------------------------------------------
    # Workspace Configuration (Optional)
    # -----------------------------------------------------------------------------
    # Prefix for workspace-specific state files
    # workspace_key_prefix = "workspaces"
  }
}

# =============================================================================
# Bootstrap Resources (Run separately before main infrastructure)
# =============================================================================
# Use these resources to create the backend infrastructure.
# Run this in a separate Terraform configuration or create manually.
#
# resource "aws_s3_bucket" "terraform_state" {
#   bucket = "myorg-gitops-platform-terraform-state-123456789012"
#
#   tags = {
#     Name        = "Terraform State Storage"
#     Environment = "shared"
#     ManagedBy   = "terraform-bootstrap"
#   }
# }
#
# resource "aws_s3_bucket_versioning" "terraform_state" {
#   bucket = aws_s3_bucket.terraform_state.id
#   versioning_configuration {
#     status = "Enabled"
#   }
# }
#
# resource "aws_s3_bucket_server_side_encryption_configuration" "terraform_state" {
#   bucket = aws_s3_bucket.terraform_state.id
#
#   rule {
#     apply_server_side_encryption_by_default {
#       sse_algorithm     = "aws:kms"
#       kms_master_key_id = aws_kms_key.terraform_state.arn
#     }
#     bucket_key_enabled = true
#   }
# }
#
# resource "aws_s3_bucket_public_access_block" "terraform_state" {
#   bucket = aws_s3_bucket.terraform_state.id
#
#   block_public_acls       = true
#   block_public_policy     = true
#   ignore_public_acls      = true
#   restrict_public_buckets = true
# }
#
# resource "aws_dynamodb_table" "terraform_lock" {
#   name         = "terraform-state-lock"
#   billing_mode = "PAY_PER_REQUEST"
#   hash_key     = "LockID"
#
#   attribute {
#     name = "LockID"
#     type = "S"
#   }
#
#   tags = {
#     Name        = "Terraform State Lock"
#     Environment = "shared"
#     ManagedBy   = "terraform-bootstrap"
#   }
# }
#
# resource "aws_kms_key" "terraform_state" {
#   description             = "KMS key for Terraform state encryption"
#   deletion_window_in_days = 30
#   enable_key_rotation     = true
#
#   tags = {
#     Name        = "Terraform State Encryption Key"
#     Environment = "shared"
#     ManagedBy   = "terraform-bootstrap"
#   }
# }
#
# resource "aws_kms_alias" "terraform_state" {
#   name          = "alias/terraform-state"
#   target_key_id = aws_kms_key.terraform_state.key_id
# }
# =============================================================================
