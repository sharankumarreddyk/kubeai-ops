# METADATA
# title: Resource Limits Required
# description: All containers must have CPU and memory limits defined
# custom:
#   severity: MEDIUM
#   category: Reliability
#   controls:
#     - CIS-Benchmark 5.4.1
# scope: package
# authors:
#   - Platform Team
package kubernetes.reliability.resource_limits

import data.lib.kubernetes
import future.keywords.in

# Deny containers without memory limits
deny[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	not is_excepted(container.name)
	not has_memory_limit(container)
	msg := sprintf(
		"Container '%s' in %s '%s' must have memory limits defined. Add resources.limits.memory",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Deny containers without CPU limits
deny[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	not is_excepted(container.name)
	not has_cpu_limit(container)
	msg := sprintf(
		"Container '%s' in %s '%s' must have CPU limits defined. Add resources.limits.cpu",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Warn containers without memory requests
warn[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	not is_excepted(container.name)
	not has_memory_request(container)
	msg := sprintf(
		"Container '%s' in %s '%s' should have memory requests defined for better scheduling",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Warn containers without CPU requests
warn[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	not is_excepted(container.name)
	not has_cpu_request(container)
	msg := sprintf(
		"Container '%s' in %s '%s' should have CPU requests defined for better scheduling",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Check for memory limit
has_memory_limit(container) {
	container.resources.limits.memory
}

# Check for CPU limit
has_cpu_limit(container) {
	container.resources.limits.cpu
}

# Check for memory request
has_memory_request(container) {
	container.resources.requests.memory
}

# Check for CPU request
has_cpu_request(container) {
	container.resources.requests.cpu
}

# Check exceptions
is_excepted(container_name) {
	exception := data.exceptions.resource_limits_exceptions[_]
	exception.name == container_name
}

is_excepted(container_name) {
	exception := data.exceptions.resource_limits_exceptions[_]
	exception.name == kubernetes.resource_name
	exception.namespace == kubernetes.resource_namespace
}
