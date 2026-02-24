# METADATA
# title: VPC Flow Logs Required
# description: VPCs must have flow logs enabled for network monitoring
# custom:
#   severity: MEDIUM
#   category: Security
#   controls:
#     - CIS AWS Benchmark 3.9
#     - AWS Security Best Practices
# scope: package
# authors:
#   - Platform Team
package terraform.aws.vpc_flow_logs

import future.keywords.in

# Deny VPCs without flow logs
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_vpc"
	resource.change.actions[_] in ["create", "update"]
	not has_flow_log(resource.address)
	not is_excepted(resource.address)
	msg := sprintf(
		"VPC '%s' must have flow logs enabled. Create an aws_flow_log resource for this VPC",
		[resource.address],
	)
}

# Warn for flow logs not capturing all traffic
warn[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_flow_log"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	config.traffic_type != "ALL"
	msg := sprintf(
		"VPC flow log '%s' captures only '%s' traffic. Consider capturing 'ALL' traffic for comprehensive monitoring",
		[resource.address, config.traffic_type],
	)
}

# Warn for flow logs without CloudWatch destination (harder to query)
warn[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_flow_log"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	config.log_destination_type == "s3"
	msg := sprintf(
		"VPC flow log '%s' sends to S3. Consider also sending to CloudWatch Logs for real-time alerting",
		[resource.address],
	)
}

# Deny flow logs with short retention (if using CloudWatch)
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_cloudwatch_log_group"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	is_flow_log_group(resource.address)
	retention := config.retention_in_days
	retention < 30
	msg := sprintf(
		"CloudWatch log group '%s' for VPC flow logs must retain logs for at least 30 days. Current: %d days",
		[resource.address, retention],
	)
}

# Check if VPC has associated flow log
has_flow_log(vpc_address) {
	resource := input.resource_changes[_]
	resource.type == "aws_flow_log"
	resource.change.actions[_] in ["create", "update", "no-op"]
	config := resource.change.after
	contains(config.vpc_id, extract_vpc_name(vpc_address))
}

has_flow_log(vpc_address) {
	resource := input.planned_values.root_module.resources[_]
	resource.type == "aws_flow_log"
	contains(resource.values.vpc_id, extract_vpc_name(vpc_address))
}

# Check if flow log is configured in the same plan
has_flow_log(vpc_address) {
	resource := input.resource_changes[_]
	resource.type == "aws_flow_log"
	resource.change.actions[_] in ["create", "update", "no-op"]
	# Reference-based check
	contains(resource.address, extract_vpc_name(vpc_address))
}

# Extract VPC name from address
extract_vpc_name(address) := name {
	parts := split(address, ".")
	name := parts[count(parts) - 1]
}

# Check if log group is for flow logs
is_flow_log_group(address) {
	contains(lower(address), "flow")
}

is_flow_log_group(address) {
	contains(lower(address), "vpc")
}

# Check exceptions
is_excepted(address) {
	exception := data.exceptions.terraform_exceptions.vpc_flow_logs[_]
	contains(address, exception.name)
}
