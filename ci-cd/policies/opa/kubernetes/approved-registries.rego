# METADATA
# title: Approved Container Registries
# description: Container images must come from approved registries
# custom:
#   severity: HIGH
#   category: Security
#   controls:
#     - Supply Chain Security
# scope: package
# authors:
#   - Platform Team
package kubernetes.security.approved_registries

import data.lib.kubernetes
import future.keywords.in

# Deny images from unapproved registries
deny[msg] {
	kubernetes.is_workload
	container := kubernetes.containers[_]
	not is_excepted(container.name)
	image := container.image
	not is_approved_registry(image)
	registry := kubernetes.image_registry(image)
	msg := sprintf(
		"Container '%s' in %s '%s' uses image from unapproved registry '%s'. Approved registries: %v",
		[container.name, kubernetes.resource_kind, kubernetes.resource_name, registry, approved_registries],
	)
}

# Get list of approved registries from data
approved_registries := registries {
	registries := data.approved_registries.approved_registries
} else := default_approved_registries

# Default approved registries if data file not loaded
default_approved_registries := [
	"gcr.io",
	"us.gcr.io",
	"eu.gcr.io",
	"asia.gcr.io",
	"ghcr.io",
	"registry.k8s.io",
	"quay.io",
]

# Get registry patterns from data
registry_patterns := patterns {
	patterns := data.approved_registries.registry_patterns
} else := []

# Check if image is from an approved registry
is_approved_registry(image) {
	registry := kubernetes.image_registry(image)
	registry in approved_registries
}

# Check against patterns (for wildcard ECR registry support)
is_approved_registry(image) {
	registry := kubernetes.image_registry(image)
	pattern := registry_patterns[_]
	regex.match(pattern, registry)
}

# Allow ECR registries (any AWS account)
is_approved_registry(image) {
	registry := kubernetes.image_registry(image)
	regex.match(`^\d{12}\.dkr\.ecr\.[a-z0-9-]+\.amazonaws\.com$`, registry)
}

# Check exceptions
is_excepted(container_name) {
	exception := data.exceptions.approved_registry_exceptions[_]
	exception.name == container_name
	exception.namespace == kubernetes.resource_namespace
}

is_excepted(container_name) {
	exception := data.exceptions.approved_registry_exceptions[_]
	exception.name == kubernetes.resource_name
	exception.namespace == kubernetes.resource_namespace
}
