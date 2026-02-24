# METADATA
# title: No Root Containers
# description: Containers must not run as root user
# custom:
#   severity: HIGH
#   category: Security
#   controls:
#     - CIS-Benchmark 5.2.6
#     - PSP Restricted
# scope: package
# authors:
#   - Platform Team
package kubernetes.security.no_root_containers

import data.lib.kubernetes
import future.keywords.in

# Deny containers running as root
deny[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	not is_excepted(container.name)
	runs_as_root(container)
	msg := sprintf(
		"Container '%s' in %s '%s' must not run as root. Set securityContext.runAsNonRoot: true and ensure runAsUser is not 0",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Deny pods without runAsNonRoot at pod level when container doesn't override
deny[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	not is_excepted(container.name)
	not has_security_context(container)
	not pod_runs_as_non_root
	msg := sprintf(
		"Container '%s' in %s '%s' has no securityContext and pod does not set runAsNonRoot: true",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Check if container explicitly runs as root
runs_as_root(container) {
	container.securityContext.runAsUser == 0
}

runs_as_root(container) {
	container.securityContext.runAsNonRoot == false
	not container.securityContext.runAsUser
}

# Check if container has security context
has_security_context(container) {
	container.securityContext.runAsNonRoot == true
}

has_security_context(container) {
	container.securityContext.runAsUser
	container.securityContext.runAsUser != 0
}

# Check if pod runs as non-root
pod_runs_as_non_root {
	kubernetes.pod_spec.securityContext.runAsNonRoot == true
}

pod_runs_as_non_root {
	kubernetes.pod_spec.securityContext.runAsUser
	kubernetes.pod_spec.securityContext.runAsUser != 0
}

# Check exceptions
is_excepted(container_name) {
	exception := data.exceptions.root_container_exceptions[_]
	exception.name == container_name
	exception.namespace == kubernetes.resource_namespace
}

is_excepted(container_name) {
	exception := data.exceptions.root_container_exceptions[_]
	exception.name == kubernetes.resource_name
	exception.namespace == kubernetes.resource_namespace
}
