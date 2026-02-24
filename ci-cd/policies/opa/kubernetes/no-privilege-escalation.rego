# METADATA
# title: No Privilege Escalation
# description: Containers must not allow privilege escalation
# custom:
#   severity: HIGH
#   category: Security
#   controls:
#     - CIS-Benchmark 5.2.5
#     - PSP Restricted
# scope: package
# authors:
#   - Platform Team
package kubernetes.security.no_privilege_escalation

import data.lib.kubernetes
import future.keywords.in

# Deny containers that allow privilege escalation
deny[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	not is_excepted(container.name)
	allows_privilege_escalation(container)
	msg := sprintf(
		"Container '%s' in %s '%s' must set securityContext.allowPrivilegeEscalation to false",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Deny containers without explicit allowPrivilegeEscalation: false
deny[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	not is_excepted(container.name)
	not has_privilege_escalation_setting(container)
	msg := sprintf(
		"Container '%s' in %s '%s' must explicitly set securityContext.allowPrivilegeEscalation: false",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Check if container allows privilege escalation
allows_privilege_escalation(container) {
	container.securityContext.allowPrivilegeEscalation == true
}

# Check if container has privilege escalation setting
has_privilege_escalation_setting(container) {
	container.securityContext.allowPrivilegeEscalation == false
}

# Check exceptions
is_excepted(container_name) {
	exception := data.exceptions.privilege_escalation_exceptions[_]
	exception.name == container_name
	exception.namespace == kubernetes.resource_namespace
}

is_excepted(container_name) {
	exception := data.exceptions.privilege_escalation_exceptions[_]
	exception.name == kubernetes.resource_name
	exception.namespace == kubernetes.resource_namespace
}
