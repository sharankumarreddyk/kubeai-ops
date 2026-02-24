# METADATA
# title: IAM No Star Permissions
# description: IAM policies must not grant wildcard permissions on all resources
# custom:
#   severity: CRITICAL
#   category: Security
#   controls:
#     - CIS AWS Benchmark 1.16
#     - AWS Security Best Practices
#     - Principle of Least Privilege
# scope: package
# authors:
#   - Platform Team
package terraform.aws.iam_no_star_permissions

import future.keywords.in

# Deny IAM policies with Action: "*" and Resource: "*"
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_iam_policy"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	policy := json.unmarshal(config.policy)
	statement := policy.Statement[_]
	statement.Effect == "Allow"
	has_star_action(statement)
	has_star_resource(statement)
	msg := sprintf(
		"IAM policy '%s' grants '*' permissions on '*' resources. This violates the principle of least privilege",
		[resource.address],
	)
}

# Deny IAM role policies with Action: "*" and Resource: "*"
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_iam_role_policy"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	policy := json.unmarshal(config.policy)
	statement := policy.Statement[_]
	statement.Effect == "Allow"
	has_star_action(statement)
	has_star_resource(statement)
	msg := sprintf(
		"IAM role policy '%s' grants '*' permissions on '*' resources. This violates the principle of least privilege",
		[resource.address],
	)
}

# Deny IAM user policies with Action: "*" and Resource: "*"
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_iam_user_policy"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	policy := json.unmarshal(config.policy)
	statement := policy.Statement[_]
	statement.Effect == "Allow"
	has_star_action(statement)
	has_star_resource(statement)
	msg := sprintf(
		"IAM user policy '%s' grants '*' permissions on '*' resources. This violates the principle of least privilege",
		[resource.address],
	)
}

# Deny IAM group policies with Action: "*" and Resource: "*"
deny[msg] {
	resource := input.resource_changes[_]
	resource.type == "aws_iam_group_policy"
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	policy := json.unmarshal(config.policy)
	statement := policy.Statement[_]
	statement.Effect == "Allow"
	has_star_action(statement)
	has_star_resource(statement)
	msg := sprintf(
		"IAM group policy '%s' grants '*' permissions on '*' resources. This violates the principle of least privilege",
		[resource.address],
	)
}

# Warn for overly broad service actions (e.g., s3:*, ec2:*)
warn[msg] {
	resource := input.resource_changes[_]
	resource.type in ["aws_iam_policy", "aws_iam_role_policy", "aws_iam_user_policy", "aws_iam_group_policy"]
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	policy := json.unmarshal(config.policy)
	statement := policy.Statement[_]
	statement.Effect == "Allow"
	action := get_actions(statement)[_]
	is_service_star_action(action)
	msg := sprintf(
		"IAM policy '%s' uses overly broad action '%s'. Consider using specific actions",
		[resource.address, action],
	)
}

# Warn for Resource: "*" even with specific actions
warn[msg] {
	resource := input.resource_changes[_]
	resource.type in ["aws_iam_policy", "aws_iam_role_policy", "aws_iam_user_policy", "aws_iam_group_policy"]
	resource.change.actions[_] in ["create", "update"]
	config := resource.change.after
	policy := json.unmarshal(config.policy)
	statement := policy.Statement[_]
	statement.Effect == "Allow"
	has_star_resource(statement)
	not has_star_action(statement)
	msg := sprintf(
		"IAM policy '%s' grants permissions on all resources ('*'). Consider restricting to specific resource ARNs",
		[resource.address],
	)
}

# Check for star action
has_star_action(statement) {
	statement.Action == "*"
}

has_star_action(statement) {
	action := statement.Action[_]
	action == "*"
}

# Check for star resource
has_star_resource(statement) {
	statement.Resource == "*"
}

has_star_resource(statement) {
	resource := statement.Resource[_]
	resource == "*"
}

# Get actions from statement
get_actions(statement) := actions {
	is_array(statement.Action)
	actions := statement.Action
}

get_actions(statement) := actions {
	is_string(statement.Action)
	actions := [statement.Action]
}

# Check if action is service-level star (e.g., s3:*, ec2:*)
is_service_star_action(action) {
	endswith(action, ":*")
}

is_service_star_action(action) {
	contains(action, "*")
	not action == "*"
}

# Check exceptions
is_excepted(address) {
	exception := data.exceptions.terraform_exceptions.iam_star_permissions[_]
	contains(address, exception.name)
}
