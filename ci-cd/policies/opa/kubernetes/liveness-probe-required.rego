# METADATA
# title: Liveness Probe Required
# description: Containers must have liveness probes configured
# custom:
#   severity: MEDIUM
#   category: Reliability
#   controls:
#     - Kubernetes Best Practices
# scope: package
# authors:
#   - Platform Team
package kubernetes.reliability.liveness_probe

import data.lib.kubernetes
import future.keywords.in

# Deny containers without liveness probe
deny[msg] {
	kubernetes.is_workload
	not is_job_or_cronjob
	container := kubernetes.containers[_]
	not is_init_container(container)
	not is_excepted(container.name)
	not has_liveness_probe(container)
	msg := sprintf(
		"Container '%s' in %s '%s' must have a livenessProbe configured for automatic recovery from failures",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Warn containers without readiness probe
warn[msg] {
	kubernetes.is_workload
	not is_job_or_cronjob
	container := kubernetes.containers[_]
	not is_init_container(container)
	not is_excepted(container.name)
	not has_readiness_probe(container)
	msg := sprintf(
		"Container '%s' in %s '%s' should have a readinessProbe for proper traffic management",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Warn for startup probes without liveness (can indicate misconfiguration)
warn[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	not is_init_container(container)
	has_startup_probe(container)
	not has_liveness_probe(container)
	msg := sprintf(
		"Container '%s' in %s '%s' has startupProbe but no livenessProbe. Consider adding liveness checks",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Check if container has liveness probe
has_liveness_probe(container) {
	container.livenessProbe
}

# Check if container has readiness probe
has_readiness_probe(container) {
	container.readinessProbe
}

# Check if container has startup probe
has_startup_probe(container) {
	container.startupProbe
}

# Check if this is a Job or CronJob (probes don't make sense for these)
is_job_or_cronjob {
	input.kind == "Job"
}

is_job_or_cronjob {
	input.kind == "CronJob"
}

# Check if container is an init container
is_init_container(container) {
	init_containers := kubernetes.pod_spec.initContainers
	init_container := init_containers[_]
	init_container.name == container.name
}

# Check exceptions
is_excepted(container_name) {
	exception := data.exceptions.liveness_probe_exceptions[_]
	exception.name == container_name
}

is_excepted(container_name) {
	exception := data.exceptions.liveness_probe_exceptions[_]
	exception.name == kubernetes.resource_name
	exception.namespace == kubernetes.resource_namespace
}
