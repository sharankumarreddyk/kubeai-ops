# METADATA
# title: No Public S3 Buckets
# description: S3 buckets must not be publicly accessible
# custom:
#   severity: CRITICAL
#   category: Security
#   controls:
#     - CIS AWS Benchmark 2.1.5
#     - AWS Security Best Practices
# scope: package
# authors:
#   - Platform Team
package terraform.aws.no_public_s3

import future.keywords.in

# Deny public ACLs on S3 buckets
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_s3_bucket_acl"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	is_public_acl(config.acl)
	msg := sprintf(
		"S3 bucket ACL '%s' uses public ACL '%s'. S3 buckets must not be publicly accessible",
		[resource.address, config.acl],
	)
}

# Deny S3 bucket public access block with permissive settings
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_s3_bucket_public_access_block"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	not config.block_public_acls == true
	msg := sprintf(
		"S3 public access block '%s' must set block_public_acls to true",
		[resource.address],
	)
}

deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_s3_bucket_public_access_block"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	not config.block_public_policy == true
	msg := sprintf(
		"S3 public access block '%s' must set block_public_policy to true",
		[resource.address],
	)
}

deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_s3_bucket_public_access_block"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	not config.ignore_public_acls == true
	msg := sprintf(
		"S3 public access block '%s' must set ignore_public_acls to true",
		[resource.address],
	)
}

deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_s3_bucket_public_access_block"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	not config.restrict_public_buckets == true
	msg := sprintf(
		"S3 public access block '%s' must set restrict_public_buckets to true",
		[resource.address],
	)
}

# Deny S3 buckets without public access block
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_s3_bucket"
	resource.change.actions[_] in ["create", "update"]
	not has_public_access_block(resource.address)
	not is_excepted(resource.address)
	msg := sprintf(
		"S3 bucket '%s' must have an aws_s3_bucket_public_access_block resource configured",
		[resource.address],
	)
}

# Deny bucket policies that allow public access
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_s3_bucket_policy"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	policy := json.unmarshal(config.policy)
	statement := policy.Statement[_]
	is_public_principal(statement.Principal)
	statement.Effect == "Allow"
	msg := sprintf(
		"S3 bucket policy '%s' allows public access with Principal '*'. This is not permitted",
		[resource.address],
	)
}

# Check for public ACLs
is_public_acl(acl) {
	public_acls := {"public-read", "public-read-write", "authenticated-read"}
	public_acls[acl]
}

# Check for public principals
is_public_principal(principal) {
	principal == "*"
}

is_public_principal(principal) {
	principal.AWS == "*"
}

is_public_principal(principal) {
	aws := principal.AWS[_]
	aws == "*"
}

# Check if bucket has public access block
has_public_access_block(bucket_address) {
	resource := input.resource_changes[_]
	resource.type == "aws_s3_bucket_public_access_block"
	resource.change.actions[_] in ["create", "update", "no-op"]
	contains(resource.address, extract_bucket_name(bucket_address))
}

has_public_access_block(bucket_address) {
	resource := input.planned_values.root_module.resources[_]
	resource.type == "aws_s3_bucket_public_access_block"
	resource.values.bucket == extract_bucket_name(bucket_address)
}

# Extract bucket name from address
extract_bucket_name(address) := name {
	parts := split(address, ".")
	name := parts[count(parts) - 1]
}

# Check exceptions
is_excepted(address) {
	exception := data.exceptions.terraform_exceptions.public_s3[_]
	contains(address, exception.name)
}
