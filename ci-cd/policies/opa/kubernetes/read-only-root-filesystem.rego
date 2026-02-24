# METADATA
# title: Read-Only Root Filesystem
# description: Containers must use read-only root filesystem
# custom:
#   severity: MEDIUM
#   category: Security
#   controls:
#     - CIS-Benchmark 5.2.4
#     - PSP Restricted
# scope: package
# authors:
#   - Platform Team
package kubernetes.security.read_only_root_filesystem

import data.lib.kubernetes
import future.keywords.in

# Deny containers without read-only root filesystem
deny[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	not is_excepted(container.name)
	not has_read_only_root_filesystem(container)
	msg := sprintf(
		"Container '%s' in %s '%s' must set securityContext.readOnlyRootFilesystem: true. Use emptyDir or PVC for writable directories",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name],
	)
}

# Check if container has read-only root filesystem
has_read_only_root_filesystem(container) {
	container.securityContext.readOnlyRootFilesystem == true
}

# Check exceptions
is_excepted(container_name) {
	exception := data.exceptions.read_only_filesystem_exceptions[_]
	exception.name == container_name
	exception.namespace == kubernetes.resource_namespace
}

is_excepted(container_name) {
	exception := data.exceptions.read_only_filesystem_exceptions[_]
	exception.name == kubernetes.resource_name
	exception.namespace == kubernetes.resource_namespace
}
