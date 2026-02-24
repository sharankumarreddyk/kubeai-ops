# METADATA
# title: RDS Encryption Required
# description: RDS instances must have storage encryption enabled
# custom:
#   severity: HIGH
#   category: Security
#   controls:
#     - CIS AWS Benchmark 2.3.1
#     - AWS Security Best Practices
# scope: package
# authors:
#   - Platform Team
package terraform.aws.rds_encryption

import future.keywords.in

# Deny RDS instances without storage encryption
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_db_instance"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	not config.storage_encrypted == true
	msg := sprintf(
		"RDS instance '%s' must have storage_encrypted set to true",
		[resource.address],
	)
}

# Deny RDS instances without KMS key (recommend CMK over default key)
warn[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_db_instance"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	config.storage_encrypted == true
	not config.kms_key_id
	msg := sprintf(
		"RDS instance '%s' uses default AWS managed key. Consider using a customer-managed KMS key for better control",
		[resource.address],
	)
}

# Deny RDS clusters without storage encryption
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_rds_cluster"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	not config.storage_encrypted == true
	msg := sprintf(
		"RDS cluster '%s' must have storage_encrypted set to true",
		[resource.address],
	)
}

# Warn RDS clusters without KMS key
warn[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_rds_cluster"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	config.storage_encrypted == true
	not config.kms_key_id
	msg := sprintf(
		"RDS cluster '%s' uses default AWS managed key. Consider using a customer-managed KMS key",
		[resource.address],
	)
}

# Deny Aurora clusters without encryption
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_rds_cluster"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	is_aurora_engine(config.engine)
	not config.storage_encrypted == true
	msg := sprintf(
		"Aurora cluster '%s' must have storage encryption enabled",
		[resource.address],
	)
}

# Check if engine is Aurora
is_aurora_engine(engine) {
	startswith(engine, "aurora")
}

# Deny unencrypted RDS snapshots
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_db_snapshot"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	not is_excepted(resource.address)
	msg := sprintf(
		"RDS snapshot '%s' will inherit encryption from source. Ensure source RDS instance is encrypted",
		[resource.address],
	)
}

# Check exceptions
is_excepted(address) {
	exception := data.exceptions.terraform_exceptions.rds_encryption[_]
	contains(address, exception.name)
}
