# METADATA
# title: S3 Encryption Required
# description: S3 buckets must have server-side encryption enabled
# custom:
#   severity: HIGH
#   category: Security
#   controls:
#     - CIS AWS Benchmark 2.1.1
#     - AWS Security Best Practices
# scope: package
# authors:
#   - Platform Team
package terraform.aws.s3_encryption

import future.keywords.in

# Deny S3 buckets without encryption configuration
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_s3_bucket"
	resource.change.actions[_] in ["create", "update"]
	not has_encryption_resource(resource.address)
	msg := sprintf(
		"S3 bucket '%s' must have server-side encryption enabled. Create an aws_s3_bucket_server_side_encryption_configuration resource",
		[resource.address],
	)
}

# Deny S3 encryption configurations without proper encryption
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_s3_bucket_server_side_encryption_configuration"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	rule := config.rule[_]
	apply := rule.apply_server_side_encryption_by_default
	not valid_encryption(apply)
	msg := sprintf(
		"S3 bucket encryption '%s' must use AES256 or aws:kms encryption algorithm",
		[resource.address],
	)
}

# Warn for AES256 (recommend KMS for better key management)
warn[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_s3_bucket_server_side_encryption_configuration"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	rule := config.rule[_]
	apply := rule.apply_server_side_encryption_by_default
	apply.sse_algorithm == "AES256"
	msg := sprintf(
		"S3 bucket encryption '%s' uses AES256. Consider using aws:kms for better key management and audit capabilities",
		[resource.address],
	)
}

# Check if bucket has associated encryption configuration
has_encryption_resource(bucket_address) {
	resource := input.resource_changes[_]
	resource.type == "aws_s3_bucket_server_side_encryption_configuration"
	resource.change.actions[_] in ["create", "update", "no-op"]
	contains(resource.address, extract_bucket_name(bucket_address))
}

# For planned resources, check if encryption is being created
has_encryption_resource(bucket_address) {
	resource := input.planned_values.root_module.resources[_]
	resource.type == "aws_s3_bucket_server_side_encryption_configuration"
	resource.values.bucket == extract_bucket_name(bucket_address)
}

# Extract bucket name from address
extract_bucket_name(address) := name {
	parts := split(address, ".")
	name := parts[count(parts) - 1]
}

# Valid encryption algorithms
valid_encryption(apply) {
	apply.sse_algorithm == "AES256"
}

valid_encryption(apply) {
	apply.sse_algorithm == "aws:kms"
}

# Check for legacy bucket-level encryption (Terraform AWS provider < 4.0)
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_s3_bucket"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	not config.server_side_encryption_configuration
	not has_encryption_resource(resource.address)
	msg := sprintf(
		"S3 bucket '%s' requires encryption. Use aws_s3_bucket_server_side_encryption_configuration",
		[resource.address],
	)
}
