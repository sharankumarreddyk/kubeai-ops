################################################################################
# S3 Module Outputs
################################################################################

output "bucket_id" {
  description = "The name of the bucket"
  value       = aws_s3_bucket.this.id
}

output "bucket_arn" {
  description = "The ARN of the bucket"
  value       = aws_s3_bucket.this.arn
}

output "bucket_domain_name" {
  description = "The bucket domain name"
  value       = aws_s3_bucket.this.bucket_domain_name
}

output "bucket_regional_domain_name" {
  description = "The bucket region-specific domain name"
  value       = aws_s3_bucket.this.bucket_regional_domain_name
}

output "bucket_hosted_zone_id" {
  description = "The Route 53 Hosted Zone ID for this bucket's region"
  value       = aws_s3_bucket.this.hosted_zone_id
}

output "bucket_region" {
  description = "The AWS region this bucket resides in"
  value       = aws_s3_bucket.this.region
}

output "bucket_website_endpoint" {
  description = "The website endpoint (if website hosting is enabled)"
  value       = try(aws_s3_bucket.this.website_endpoint, null)
}

output "bucket_website_domain" {
  description = "The domain of the website endpoint (if website hosting is enabled)"
  value       = try(aws_s3_bucket.this.website_domain, null)
}

#------------------------------------------------------------------------------
# Versioning Output
#------------------------------------------------------------------------------

output "versioning_enabled" {
  description = "Whether versioning is enabled"
  value       = aws_s3_bucket_versioning.this.versioning_configuration[0].status == "Enabled"
}

#------------------------------------------------------------------------------
# Encryption Output
#------------------------------------------------------------------------------

output "encryption_algorithm" {
  description = "The server-side encryption algorithm used"
  value       = var.sse_algorithm
}

output "kms_key_id" {
  description = "The KMS key ID used for encryption (if applicable)"
  value       = var.sse_algorithm == "aws:kms" ? var.kms_key_id : null
}
