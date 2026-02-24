# METADATA
# title: EKS Encryption Required
# description: EKS clusters must have secrets encryption enabled
# custom:
#   severity: HIGH
#   category: Security
#   controls:
#     - CIS EKS Benchmark 5.3.1
#     - AWS Security Best Practices
# scope: package
# authors:
#   - Platform Team
package terraform.aws.eks_encryption

import future.keywords.in

# Deny EKS clusters without secrets encryption
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_eks_cluster"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	not has_secrets_encryption(config)
	msg := sprintf(
		"EKS cluster '%s' must have secrets encryption enabled. Configure encryption_config with 'secrets' resource",
		[resource.address],
	)
}

# Warn for EKS clusters without envelope encryption
warn[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_eks_cluster"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	has_secrets_encryption(config)
	not has_kms_key(config)
	msg := sprintf(
		"EKS cluster '%s' should use a customer-managed KMS key for secrets encryption",
		[resource.address],
	)
}

# Deny EKS clusters with public endpoint and no access restrictions
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_eks_cluster"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	vpc_config := config.vpc_config[_]
	vpc_config.endpoint_public_access == true
	not has_public_access_cidrs(vpc_config)
	msg := sprintf(
		"EKS cluster '%s' has public endpoint enabled without CIDR restrictions. Add public_access_cidrs or disable public endpoint",
		[resource.address],
	)
}

# Warn for EKS clusters with public endpoint
warn[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_eks_cluster"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	vpc_config := config.vpc_config[_]
	vpc_config.endpoint_public_access == true
	msg := sprintf(
		"EKS cluster '%s' has public endpoint enabled. Consider using private endpoint only for better security",
		[resource.address],
	)
}

# Deny EKS clusters without private endpoint
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_eks_cluster"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	vpc_config := config.vpc_config[_]
	not vpc_config.endpoint_private_access == true
	msg := sprintf(
		"EKS cluster '%s' must have private endpoint access enabled",
		[resource.address],
	)
}

# Deny EKS node groups without encrypted volumes
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_eks_node_group"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	launch_template := config.launch_template[_]
	not is_excepted(resource.address)
	msg := sprintf(
		"EKS node group '%s' should use a launch template with encrypted EBS volumes",
		[resource.address],
	)
}

# Check for secrets encryption
has_secrets_encryption(config) {
	encryption := config.encryption_config[_]
	resources := encryption.resources[_]
	resources == "secrets"
}

# Check for KMS key in encryption config
has_kms_key(config) {
	encryption := config.encryption_config[_]
	encryption.provider[_].key_arn
}

# Check for public access CIDRs
has_public_access_cidrs(vpc_config) {
	cidrs := vpc_config.public_access_cidrs
	count(cidrs) > 0
	not allows_all_cidrs(cidrs)
}

# Check if CIDRs allow all traffic
allows_all_cidrs(cidrs) {
	cidr := cidrs[_]
	cidr == "0.0.0.0/0"
}

# Check exceptions
is_excepted(address) {
	exception := data.exceptions.terraform_exceptions.eks_encryption[_]
	contains(address, exception.name)
}
