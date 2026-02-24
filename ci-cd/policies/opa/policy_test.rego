# METADATA
# title: OPA Policy Unit Tests
# description: Comprehensive unit tests for all Kubernetes and Terraform policies
# scope: package
# authors:
#   - Platform Team
package policy_test

import data.kubernetes.security.no_root_containers
import data.kubernetes.security.no_privilege_escalation
import data.kubernetes.security.read_only_root_filesystem
import data.kubernetes.security.no_host_network
import data.kubernetes.security.security_context_required
import data.kubernetes.security.approved_registries
import data.kubernetes.reliability.resource_limits
import data.kubernetes.reliability.no_latest_tag
import data.kubernetes.reliability.liveness_probe
import data.kubernetes.operations.required_labels
import data.terraform.aws.s3_encryption
import data.terraform.aws.rds_encryption
import data.terraform.aws.no_public_s3
import data.terraform.aws.vpc_flow_logs
import data.terraform.aws.eks_encryption
import data.terraform.aws.iam_no_star_permissions

import future.keywords.in

# =============================================================================
# Test Fixtures - Kubernetes
# =============================================================================

# Compliant Deployment
compliant_deployment := {
	"apiVersion": "apps/v1",
	"kind": "Deployment",
	"metadata": {
		"name": "my-app",
		"namespace": "default",
		"labels": {
			"app": "my-app",
			"version": "1.0.0",
			"team": "platform",
			"owner": "platform-team@example.com",
		},
	},
	"spec": {
		"replicas": 1,
		"selector": {"matchLabels": {"app": "my-app"}},
		"template": {
			"metadata": {
				"labels": {
					"app": "my-app",
					"version": "1.0.0",
					"team": "platform",
					"owner": "platform-team@example.com",
				},
			},
			"spec": {
				"securityContext": {"runAsNonRoot": true, "runAsUser": 1000, "fsGroup": 1000},
				"containers": [{
					"name": "app",
					"image": "gcr.io/my-project/my-app:v1.2.3",
					"resources": {
						"limits": {"memory": "256Mi", "cpu": "500m"},
						"requests": {"memory": "128Mi", "cpu": "250m"},
					},
					"securityContext": {
						"allowPrivilegeEscalation": false,
						"readOnlyRootFilesystem": true,
						"capabilities": {"drop": ["ALL"]},
					},
					"livenessProbe": {"httpGet": {"path": "/healthz", "port": 8080}},
					"readinessProbe": {"httpGet": {"path": "/ready", "port": 8080}},
				}],
			},
		},
	},
}

# Non-compliant: runs as root
root_deployment := {
	"apiVersion": "apps/v1",
	"kind": "Deployment",
	"metadata": {"name": "root-app", "namespace": "default"},
	"spec": {
		"template": {
			"metadata": {"labels": {"app": "root-app"}},
			"spec": {
				"containers": [{
					"name": "app",
					"image": "gcr.io/my-project/my-app:v1.0.0",
					"securityContext": {"runAsUser": 0},
				}],
			},
		},
	},
}

# Non-compliant: no resource limits
no_limits_deployment := {
	"apiVersion": "apps/v1",
	"kind": "Deployment",
	"metadata": {"name": "no-limits", "namespace": "default"},
	"spec": {
		"template": {
			"metadata": {"labels": {"app": "no-limits"}},
			"spec": {
				"securityContext": {"runAsNonRoot": true},
				"containers": [{
					"name": "app",
					"image": "gcr.io/my-project/my-app:v1.0.0",
					"securityContext": {"allowPrivilegeEscalation": false},
				}],
			},
		},
	},
}

# Non-compliant: uses latest tag
latest_tag_deployment := {
	"apiVersion": "apps/v1",
	"kind": "Deployment",
	"metadata": {"name": "latest-app", "namespace": "default"},
	"spec": {
		"template": {
			"metadata": {"labels": {"app": "latest-app"}},
			"spec": {
				"securityContext": {"runAsNonRoot": true},
				"containers": [{
					"name": "app",
					"image": "gcr.io/my-project/my-app:latest",
				}],
			},
		},
	},
}

# Non-compliant: unapproved registry
unapproved_registry_deployment := {
	"apiVersion": "apps/v1",
	"kind": "Deployment",
	"metadata": {"name": "bad-registry", "namespace": "default"},
	"spec": {
		"template": {
			"metadata": {"labels": {"app": "bad-registry"}},
			"spec": {
				"securityContext": {"runAsNonRoot": true},
				"containers": [{
					"name": "app",
					"image": "docker.io/library/nginx:1.21",
				}],
			},
		},
	},
}

# Non-compliant: missing labels
missing_labels_deployment := {
	"apiVersion": "apps/v1",
	"kind": "Deployment",
	"metadata": {"name": "no-labels", "namespace": "default"},
	"spec": {
		"template": {
			"metadata": {"labels": {"app": "no-labels"}},
			"spec": {
				"securityContext": {"runAsNonRoot": true},
				"containers": [{"name": "app", "image": "gcr.io/my-project/my-app:v1.0.0"}],
			},
		},
	},
}

# Non-compliant: allows privilege escalation
privilege_escalation_deployment := {
	"apiVersion": "apps/v1",
	"kind": "Deployment",
	"metadata": {"name": "priv-esc", "namespace": "default"},
	"spec": {
		"template": {
			"metadata": {"labels": {"app": "priv-esc"}},
			"spec": {
				"securityContext": {"runAsNonRoot": true},
				"containers": [{
					"name": "app",
					"image": "gcr.io/my-project/my-app:v1.0.0",
					"securityContext": {"allowPrivilegeEscalation": true},
				}],
			},
		},
	},
}

# Non-compliant: no read-only filesystem
writable_fs_deployment := {
	"apiVersion": "apps/v1",
	"kind": "Deployment",
	"metadata": {"name": "writable-fs", "namespace": "default"},
	"spec": {
		"template": {
			"metadata": {"labels": {"app": "writable-fs"}},
			"spec": {
				"securityContext": {"runAsNonRoot": true},
				"containers": [{
					"name": "app",
					"image": "gcr.io/my-project/my-app:v1.0.0",
					"securityContext": {"allowPrivilegeEscalation": false},
				}],
			},
		},
	},
}

# Non-compliant: uses host network
host_network_deployment := {
	"apiVersion": "apps/v1",
	"kind": "Deployment",
	"metadata": {"name": "host-network", "namespace": "default"},
	"spec": {
		"template": {
			"metadata": {"labels": {"app": "host-network"}},
			"spec": {
				"hostNetwork": true,
				"securityContext": {"runAsNonRoot": true},
				"containers": [{
					"name": "app",
					"image": "gcr.io/my-project/my-app:v1.0.0",
				}],
			},
		},
	},
}

# Non-compliant: no liveness probe
no_probe_deployment := {
	"apiVersion": "apps/v1",
	"kind": "Deployment",
	"metadata": {"name": "no-probe", "namespace": "default"},
	"spec": {
		"template": {
			"metadata": {"labels": {"app": "no-probe"}},
			"spec": {
				"securityContext": {"runAsNonRoot": true},
				"containers": [{
					"name": "app",
					"image": "gcr.io/my-project/my-app:v1.0.0",
					"securityContext": {"allowPrivilegeEscalation": false},
				}],
			},
		},
	},
}

# Non-compliant: no security context
no_security_context_deployment := {
	"apiVersion": "apps/v1",
	"kind": "Deployment",
	"metadata": {"name": "no-sec-ctx", "namespace": "default"},
	"spec": {
		"template": {
			"metadata": {"labels": {"app": "no-sec-ctx"}},
			"spec": {"containers": [{
				"name": "app",
				"image": "gcr.io/my-project/my-app:v1.0.0",
			}]},
		},
	},
}

# =============================================================================
# Test Fixtures - Terraform
# =============================================================================

# Compliant S3 bucket with encryption
compliant_s3_plan := {
	"resource_changes": [
		{
			"address": "aws_s3_bucket.my_bucket",
			"type": "aws_s3_bucket",
			"change": {"actions": ["create"], "after": {"bucket": "my-secure-bucket"}},
		},
		{
			"address": "aws_s3_bucket_server_side_encryption_configuration.my_bucket",
			"type": "aws_s3_bucket_server_side_encryption_configuration",
			"change": {
				"actions": ["create"],
				"after": {"rule": [{"apply_server_side_encryption_by_default": {"sse_algorithm": "aws:kms", "kms_master_key_id": "arn:aws:kms:us-east-1:123456789012:key/12345678-1234-1234-1234-123456789012"}}]},
			},
		},
		{
			"address": "aws_s3_bucket_public_access_block.my_bucket",
			"type": "aws_s3_bucket_public_access_block",
			"change": {
				"actions": ["create"],
				"after": {
					"block_public_acls": true,
					"block_public_policy": true,
					"ignore_public_acls": true,
					"restrict_public_buckets": true,
				},
			},
		},
	],
	"planned_values": {"root_module": {"resources": []}},
}

# Non-compliant: S3 without encryption
unencrypted_s3_plan := {
	"resource_changes": [{
		"address": "aws_s3_bucket.my_bucket",
		"type": "aws_s3_bucket",
		"change": {"actions": ["create"], "after": {"bucket": "my-unencrypted-bucket"}},
	}],
	"planned_values": {"root_module": {"resources": []}},
}

# Non-compliant: public S3 bucket
public_s3_plan := {
	"resource_changes": [{
		"address": "aws_s3_bucket_acl.public_bucket",
		"type": "aws_s3_bucket_acl",
		"change": {"actions": ["create"], "after": {"acl": "public-read"}},
	}],
	"planned_values": {"root_module": {"resources": []}},
}

# Compliant RDS with encryption
compliant_rds_plan := {
	"resource_changes": [{
		"address": "aws_db_instance.my_db",
		"type": "aws_db_instance",
		"change": {
			"actions": ["create"],
			"after": {
				"storage_encrypted": true,
				"kms_key_id": "arn:aws:kms:us-east-1:123456789012:key/12345678-1234-1234-1234-123456789012",
			},
		},
	}],
}

# Non-compliant: RDS without encryption
unencrypted_rds_plan := {
	"resource_changes": [{
		"address": "aws_db_instance.my_db",
		"type": "aws_db_instance",
		"change": {"actions": ["create"], "after": {"storage_encrypted": false}},
	}],
}

# Compliant EKS with encryption
compliant_eks_plan := {
	"resource_changes": [{
		"address": "aws_eks_cluster.my_cluster",
		"type": "aws_eks_cluster",
		"change": {
			"actions": ["create"],
			"after": {
				"encryption_config": [{
					"resources": ["secrets"],
					"provider": [{"key_arn": "arn:aws:kms:us-east-1:123456789012:key/12345678-1234-1234-1234-123456789012"}],
				}],
				"vpc_config": [{
					"endpoint_private_access": true,
					"endpoint_public_access": false,
				}],
			},
		},
	}],
}

# Non-compliant: EKS without secrets encryption
unencrypted_eks_plan := {
	"resource_changes": [{
		"address": "aws_eks_cluster.my_cluster",
		"type": "aws_eks_cluster",
		"change": {
			"actions": ["create"],
			"after": {"vpc_config": [{
				"endpoint_private_access": true,
				"endpoint_public_access": false,
			}]},
		},
	}],
}

# Non-compliant: IAM policy with star permissions
star_iam_plan := {
	"resource_changes": [{
		"address": "aws_iam_policy.admin_policy",
		"type": "aws_iam_policy",
		"change": {
			"actions": ["create"],
			"after": {"policy": "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":\"*\",\"Resource\":\"*\"}]}"},
		},
	}],
}

# Compliant IAM policy
compliant_iam_plan := {
	"resource_changes": [{
		"address": "aws_iam_policy.s3_read_policy",
		"type": "aws_iam_policy",
		"change": {
			"actions": ["create"],
			"after": {"policy": "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":[\"s3:GetObject\",\"s3:ListBucket\"],\"Resource\":[\"arn:aws:s3:::my-bucket\",\"arn:aws:s3:::my-bucket/*\"]}]}"},
		},
	}],
}

# =============================================================================
# Kubernetes Tests - No Root Containers
# =============================================================================

test_no_root_containers_compliant {
	count(no_root_containers.deny) == 0 with input as compliant_deployment
}

test_no_root_containers_deny_root_user {
	count(no_root_containers.deny) > 0 with input as root_deployment
}

# =============================================================================
# Kubernetes Tests - Resource Limits
# =============================================================================

test_resource_limits_compliant {
	count(resource_limits.deny) == 0 with input as compliant_deployment
}

test_resource_limits_deny_no_limits {
	count(resource_limits.deny) > 0 with input as no_limits_deployment
}

# =============================================================================
# Kubernetes Tests - No Latest Tag
# =============================================================================

test_no_latest_tag_compliant {
	count(no_latest_tag.deny) == 0 with input as compliant_deployment
}

test_no_latest_tag_deny_latest {
	count(no_latest_tag.deny) > 0 with input as latest_tag_deployment
}

# =============================================================================
# Kubernetes Tests - Approved Registries
# =============================================================================

test_approved_registries_compliant {
	count(approved_registries.deny) == 0 with input as compliant_deployment
}

test_approved_registries_deny_unapproved {
	count(approved_registries.deny) > 0 with input as unapproved_registry_deployment
}

# =============================================================================
# Kubernetes Tests - Required Labels
# =============================================================================

test_required_labels_compliant {
	count(required_labels.deny) == 0 with input as compliant_deployment
}

test_required_labels_deny_missing {
	count(required_labels.deny) > 0 with input as missing_labels_deployment
}

# =============================================================================
# Kubernetes Tests - No Privilege Escalation
# =============================================================================

test_no_privilege_escalation_compliant {
	count(no_privilege_escalation.deny) == 0 with input as compliant_deployment
}

test_no_privilege_escalation_deny {
	count(no_privilege_escalation.deny) > 0 with input as privilege_escalation_deployment
}

# =============================================================================
# Kubernetes Tests - Read-Only Root Filesystem
# =============================================================================

test_read_only_root_filesystem_compliant {
	count(read_only_root_filesystem.deny) == 0 with input as compliant_deployment
}

test_read_only_root_filesystem_deny {
	count(read_only_root_filesystem.deny) > 0 with input as writable_fs_deployment
}

# =============================================================================
# Kubernetes Tests - No Host Network
# =============================================================================

test_no_host_network_compliant {
	count(no_host_network.deny) == 0 with input as compliant_deployment
}

test_no_host_network_deny {
	count(no_host_network.deny) > 0 with input as host_network_deployment
}

# =============================================================================
# Kubernetes Tests - Liveness Probe Required
# =============================================================================

test_liveness_probe_compliant {
	count(liveness_probe.deny) == 0 with input as compliant_deployment
}

test_liveness_probe_deny {
	count(liveness_probe.deny) > 0 with input as no_probe_deployment
}

# =============================================================================
# Kubernetes Tests - Security Context Required
# =============================================================================

test_security_context_compliant {
	count(security_context_required.deny) == 0 with input as compliant_deployment
}

test_security_context_deny {
	count(security_context_required.deny) > 0 with input as no_security_context_deployment
}

# =============================================================================
# Terraform Tests - S3 Encryption
# =============================================================================

test_s3_encryption_compliant {
	count(s3_encryption.deny) == 0 with input as compliant_s3_plan
}

test_s3_encryption_deny_unencrypted {
	count(s3_encryption.deny) > 0 with input as unencrypted_s3_plan
}

# =============================================================================
# Terraform Tests - No Public S3
# =============================================================================

test_no_public_s3_compliant {
	count(no_public_s3.deny) == 0 with input as compliant_s3_plan
}

test_no_public_s3_deny_public {
	count(no_public_s3.deny) > 0 with input as public_s3_plan
}

# =============================================================================
# Terraform Tests - RDS Encryption
# =============================================================================

test_rds_encryption_compliant {
	count(rds_encryption.deny) == 0 with input as compliant_rds_plan
}

test_rds_encryption_deny_unencrypted {
	count(rds_encryption.deny) > 0 with input as unencrypted_rds_plan
}

# =============================================================================
# Terraform Tests - EKS Encryption
# =============================================================================

test_eks_encryption_compliant {
	count(eks_encryption.deny) == 0 with input as compliant_eks_plan
}

test_eks_encryption_deny_unencrypted {
	count(eks_encryption.deny) > 0 with input as unencrypted_eks_plan
}

# =============================================================================
# Terraform Tests - IAM No Star Permissions
# =============================================================================

test_iam_no_star_compliant {
	count(iam_no_star_permissions.deny) == 0 with input as compliant_iam_plan
}

test_iam_no_star_deny_star {
	count(iam_no_star_permissions.deny) > 0 with input as star_iam_plan
}
