# METADATA
# title: Required Labels
# description: Resources must have required labels for identification and management
# custom:
#   severity: LOW
#   category: Operations
#   controls:
#     - Kubernetes Best Practices
# scope: package
# authors:
#   - Platform Team
package kubernetes.operations.required_labels

import data.lib.kubernetes
import future.keywords.in

# Deny resources missing required labels
deny[msg] {
	kubernetes.is_workload
	required := required_label_keys[_]
	not has_label(required)
	msg := sprintf(
		"%s '%s' is missing required label '%s'. All workloads must have labels: %v",
		[kubernetes.resource_kind, kubernetes.resource_name, required, required_label_keys],
	)
}

# Deny resources with invalid label values
deny[msg] {
	kubernetes.is_workload
	label := required_labels_with_values[_]
	has_label(label.key)
	not has_valid_label_value(label)
	label_value := input.metadata.labels[label.key]
	msg := sprintf(
		"%s '%s' has invalid value '%s' for label '%s'. Allowed values: %v",
		[kubernetes.resource_kind, kubernetes.resource_name, label_value, label.key, label.allowed_values],
	)
}

# Warn for missing recommended labels
warn[msg] {
	kubernetes.is_workload
	recommended := recommended_label_keys[_]
	not has_label(recommended)
	msg := sprintf(
		"%s '%s' is missing recommended label '%s'",
		[kubernetes.resource_kind, kubernetes.resource_name, recommended],
	)
}

# Get required labels from data file
required_labels := labels {
	labels := data.required_labels.required_labels
} else := default_required_labels

# Default required labels
default_required_labels := [
	{"key": "app", "description": "Application name"},
	{"key": "version", "description": "Application version"},
	{"key": "team", "description": "Owning team"},
	{"key": "owner", "description": "Owner contact"},
]

# Get recommended labels from data file
recommended_labels := labels {
	labels := data.required_labels.recommended_labels
} else := []

# Extract just the keys from required labels
required_label_keys[key] {
	label := required_labels[_]
	key := label.key
}

# Extract keys from recommended labels
recommended_label_keys[key] {
	label := recommended_labels[_]
	key := label.key
}

# Get required labels that have allowed_values defined
required_labels_with_values[label] {
	label := required_labels[_]
	label.allowed_values
}

# Check if resource has a specific label
has_label(key) {
	input.metadata.labels[key]
}

# Check if label has valid value
has_valid_label_value(label) {
	value := input.metadata.labels[label.key]
	value in label.allowed_values
}

# Also validate pod template labels for workloads
deny[msg] {
	kubernetes.is_workload
	input.kind != "Pod"
	required := required_label_keys[_]
	not has_pod_label(required)
	msg := sprintf(
		"%s '%s' pod template is missing required label '%s'",
		[kubernetes.resource_kind, kubernetes.resource_name, required],
	)
}

# Check if pod template has a label
has_pod_label(key) {
	kubernetes.pod_metadata.labels[key]
}
