# METADATA
# title: Security Context Required
# description: Pods and containers must have security context configured
# custom:
#   severity: HIGH
#   category: Security
#   controls:
#     - CIS-Benchmark 5.2.1
#     - PSP Restricted
# scope: package
# authors:
#   - Platform Team
package kubernetes.security.security_context_required

import data.lib.kubernetes
import future.keywords.in

# Deny pods without security context
deny[msg] {
	kubernetes.is_workload
	not has_pod_security_context
	msg := sprintf(
		"%s '%s' must have a pod-level securityContext defined with at least runAsNonRoot or runAsUser",
		[kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Deny containers without security context
deny[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	not has_container_security_context(container)
	msg := sprintf(
		"Container '%s' in %s '%s' must have a securityContext defined",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Warn for missing capabilities drop
warn[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	has_container_security_context(container)
	not drops_all_capabilities(container)
	msg := sprintf(
		"Container '%s' in %s '%s' should drop all capabilities. Add securityContext.capabilities.drop: ['ALL']",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Deny containers with privileged mode
deny[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	container.securityContext.privileged == true
	msg := sprintf(
		"Container '%s' in %s '%s' must not run in privileged mode",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Warn for added capabilities
warn[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	cap := container.securityContext.capabilities.add[_]
	cap != "NET_BIND_SERVICE"
	msg := sprintf(
		"Container '%s' in %s '%s' adds capability '%s'. Review if this is necessary",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name, cap],
	)
}

# Check if pod has security context
has_pod_security_context {
	kubernetes.pod_spec.securityContext.runAsNonRoot
}

has_pod_security_context {
	kubernetes.pod_spec.securityContext.runAsUser
}

has_pod_security_context {
	kubernetes.pod_spec.securityContext.fsGroup
}

has_pod_security_context {
	kubernetes.pod_spec.securityContext.seccompProfile
}

# Check if container has security context
has_container_security_context(container) {
	container.securityContext
	count(object.keys(container.securityContext)) > 0
}

# Check if container drops all capabilities
drops_all_capabilities(container) {
	caps := container.securityContext.capabilities.drop
	all_cap := caps[_]
	upper(all_cap) == "ALL"
}
