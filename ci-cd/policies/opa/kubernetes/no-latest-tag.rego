# METADATA
# title: No Latest Tag
# description: Container images must not use the :latest tag or be untagged
# custom:
#   severity: MEDIUM
#   category: Reliability
#   controls:
#     - GitOps Best Practices
# scope: package
# authors:
#   - Platform Team
package kubernetes.reliability.no_latest_tag

import data.lib.kubernetes
import future.keywords.in

# Deny images with :latest tag
deny[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	not is_excepted(container.name)
	image := container.image
	has_latest_tag(image)
	msg := sprintf(
		"Container '%s' in %s '%s' uses :latest tag in image '%s'. Use a specific version tag for reproducible deployments",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name, image],
	)
}

# Deny images with no tag (implicit :latest)
deny[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	not is_excepted(container.name)
	image := container.image
	has_no_tag(image)
	msg := sprintf(
		"Container '%s' in %s '%s' uses untagged image '%s'. Specify an explicit version tag",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name, image],
	)
}

# Warn for mutable tags (not semver-like)
warn[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	not is_excepted(container.name)
	image := container.image
	not has_latest_tag(image)
	not has_no_tag(image)
	tag := kubernetes.image_tag(image)
	not is_immutable_tag(tag)
	msg := sprintf(
		"Container '%s' in %s '%s' uses potentially mutable tag '%s'. Consider using SHA digest or semantic version",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name, tag],
	)
}

# Check if image has :latest tag
has_latest_tag(image) {
	endswith(image, ":latest")
}

# Check if image has no tag
has_no_tag(image) {
	not contains(image, ":")
}

has_no_tag(image) {
	# Handle case where image has @ for digest but no tag
	contains(image, "@")
	parts := split(image, "@")
	not contains(parts[0], ":")
}

# Check if tag appears to be immutable (semver, SHA, or date-based)
is_immutable_tag(tag) {
	# SHA digest
	startswith(tag, "sha256:")
}

is_immutable_tag(tag) {
	# Semantic version (v1.2.3 or 1.2.3)
	regex.match(`^v?\d+\.\d+\.\d+(-[a-zA-Z0-9.]+)?$`, tag)
}

is_immutable_tag(tag) {
	# Date-based (2024-01-15, 20240115)
	regex.match(`^\d{4}[-]?\d{2}[-]?\d{2}`, tag)
}

is_immutable_tag(tag) {
	# Git SHA (7+ hex chars)
	regex.match(`^[a-f0-9]{7,40}$`, tag)
}

# Check exceptions
is_excepted(container_name) {
	exception := data.exceptions.latest_tag_exceptions[_]
	exception.name == container_name
}

is_excepted(container_name) {
	exception := data.exceptions.latest_tag_exceptions[_]
	exception.name == kubernetes.resource_name
	exception.namespace == kubernetes.resource_namespace
}
