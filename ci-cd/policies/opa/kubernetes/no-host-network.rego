# METADATA
# title: No Host Network Access
# description: Pods must not use host networking, PID namespace, or IPC namespace
# custom:
#   severity: HIGH
#   category: Security
#   controls:
#     - CIS-Benchmark 5.2.2
#     - CIS-Benchmark 5.2.3
#     - CIS-Benchmark 5.2.4
#     - PSP Restricted
# scope: package
# authors:
#   - Platform Team
package kubernetes.security.no_host_network

import data.lib.kubernetes
import future.keywords.in

# Deny pods using host network
deny[msg] {
	kubernetes.is_workload
	not is_excepted
	kubernetes.pod_spec.hostNetwork == true
	msg := sprintf(
		"%s '%s' must not use hostNetwork: true. This allows the pod to see all network traffic on the node",
		[kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Deny pods using host PID namespace
deny[msg] {
	kubernetes.is_workload
	not is_excepted
	kubernetes.pod_spec.hostPID == true
	msg := sprintf(
		"%s '%s' must not use hostPID: true. This allows the pod to see all processes on the node",
		[kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Deny pods using host IPC namespace
deny[msg] {
	kubernetes.is_workload
	not is_excepted
	kubernetes.pod_spec.hostIPC == true
	msg := sprintf(
		"%s '%s' must not use hostIPC: true. This allows the pod to access host IPC resources",
		[kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Warn for host ports
warn[msg] {
	kubernetes.is_workload
	not is_excepted
	container := kubernetes.containers[_]
	port := container.ports[_]
	port.hostPort
	port.hostPort > 0
	msg := sprintf(
		"Container '%s' in %s '%s' uses hostPort %d. Consider using a Service instead",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name, port.hostPort],
	)
}

# Check exceptions
is_excepted {
	exception := data.exceptions.host_network_exceptions[_]
	exception.name == kubernetes.resource_name
	exception.namespace == kubernetes.resource_namespace
}

is_excepted {
	# System namespaces are often excepted
	kubernetes.resource_namespace == "kube-system"
}
