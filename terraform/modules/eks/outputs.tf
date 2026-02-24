################################################################################
# Cluster Outputs
################################################################################

output "cluster_name" {
  description = "The name of the EKS cluster"
  value       = aws_eks_cluster.this.name
}

output "cluster_id" {
  description = "The ID of the EKS cluster (same as cluster_name for EKS)"
  value       = aws_eks_cluster.this.id
}

output "cluster_arn" {
  description = "The Amazon Resource Name (ARN) of the cluster"
  value       = aws_eks_cluster.this.arn
}

output "cluster_endpoint" {
  description = "The endpoint for the Kubernetes API server"
  value       = aws_eks_cluster.this.endpoint
}

output "cluster_certificate_authority_data" {
  description = "Base64 encoded certificate data required to communicate with the cluster"
  value       = aws_eks_cluster.this.certificate_authority[0].data
}

output "cluster_version" {
  description = "The Kubernetes server version for the EKS cluster"
  value       = aws_eks_cluster.this.version
}

output "cluster_platform_version" {
  description = "The platform version for the EKS cluster"
  value       = aws_eks_cluster.this.platform_version
}

output "cluster_status" {
  description = "The status of the EKS cluster (CREATING, ACTIVE, DELETING, FAILED)"
  value       = aws_eks_cluster.this.status
}

################################################################################
# Cluster Security Group Outputs
################################################################################

output "cluster_security_group_id" {
  description = "Security group ID attached to the EKS cluster control plane"
  value       = aws_security_group.cluster.id
}

output "cluster_security_group_arn" {
  description = "Amazon Resource Name (ARN) of the cluster security group"
  value       = aws_security_group.cluster.arn
}

output "cluster_primary_security_group_id" {
  description = "The cluster primary security group ID created by EKS cluster"
  value       = aws_eks_cluster.this.vpc_config[0].cluster_security_group_id
}

################################################################################
# Cluster IAM Role Outputs
################################################################################

output "cluster_iam_role_name" {
  description = "IAM role name of the EKS cluster"
  value       = aws_iam_role.cluster.name
}

output "cluster_iam_role_arn" {
  description = "IAM role ARN of the EKS cluster"
  value       = aws_iam_role.cluster.arn
}

output "cluster_iam_role_unique_id" {
  description = "Stable and unique string identifying the IAM role"
  value       = aws_iam_role.cluster.unique_id
}

################################################################################
# OIDC Provider Outputs
################################################################################

output "oidc_provider_arn" {
  description = "The ARN of the OIDC Provider for IRSA"
  value       = aws_iam_openid_connect_provider.eks.arn
}

output "oidc_provider_url" {
  description = "The URL of the OIDC Provider (without https://)"
  value       = replace(aws_iam_openid_connect_provider.eks.url, "https://", "")
}

output "oidc_issuer_url" {
  description = "The URL of the OIDC Issuer"
  value       = aws_eks_cluster.this.identity[0].oidc[0].issuer
}

################################################################################
# Node Group Outputs
################################################################################

output "node_group_role_name" {
  description = "IAM role name of the EKS node groups"
  value       = aws_iam_role.node.name
}

output "node_group_role_arn" {
  description = "IAM role ARN of the EKS node groups"
  value       = aws_iam_role.node.arn
}

output "node_security_group_id" {
  description = "Security group ID attached to the EKS node groups"
  value       = aws_security_group.node.id
}

output "node_security_group_arn" {
  description = "Amazon Resource Name (ARN) of the node security group"
  value       = aws_security_group.node.arn
}

output "node_groups" {
  description = "Map of attribute maps for all EKS managed node groups"
  value = {
    for k, v in aws_eks_node_group.this : k => {
      arn           = v.arn
      id            = v.id
      status        = v.status
      capacity_type = v.capacity_type
      disk_size     = v.disk_size
      instance_types = v.instance_types
      labels        = v.labels
      scaling_config = {
        desired_size = v.scaling_config[0].desired_size
        max_size     = v.scaling_config[0].max_size
        min_size     = v.scaling_config[0].min_size
      }
      resources = v.resources
    }
  }
}

################################################################################
# Fargate Profile Outputs
################################################################################

output "fargate_profile_role_arn" {
  description = "IAM role ARN of the Fargate profiles"
  value       = length(var.fargate_profiles) > 0 ? aws_iam_role.fargate[0].arn : null
}

output "fargate_profiles" {
  description = "Map of attribute maps for all Fargate profiles"
  value = {
    for k, v in aws_eks_fargate_profile.this : k => {
      arn                = v.arn
      id                 = v.id
      status             = v.status
      pod_execution_role_arn = v.pod_execution_role_arn
    }
  }
}

################################################################################
# KMS Key Outputs
################################################################################

output "kms_key_arn" {
  description = "The Amazon Resource Name (ARN) of the KMS key"
  value       = var.create_kms_key ? aws_kms_key.eks[0].arn : null
}

output "kms_key_id" {
  description = "The globally unique identifier for the KMS key"
  value       = var.create_kms_key ? aws_kms_key.eks[0].key_id : null
}

################################################################################
# CloudWatch Log Group Outputs
################################################################################

output "cloudwatch_log_group_name" {
  description = "Name of the CloudWatch log group for cluster logging"
  value       = var.create_cloudwatch_log_group ? aws_cloudwatch_log_group.eks[0].name : null
}

output "cloudwatch_log_group_arn" {
  description = "ARN of the CloudWatch log group for cluster logging"
  value       = var.create_cloudwatch_log_group ? aws_cloudwatch_log_group.eks[0].arn : null
}

################################################################################
# Addon Outputs
################################################################################

output "vpc_cni_addon" {
  description = "VPC CNI addon details"
  value = var.enable_vpc_cni_addon ? {
    arn           = aws_eks_addon.vpc_cni[0].arn
    version       = aws_eks_addon.vpc_cni[0].addon_version
    role_arn      = aws_iam_role.vpc_cni[0].arn
    configuration = aws_eks_addon.vpc_cni[0].configuration_values
  } : null
}

output "coredns_addon" {
  description = "CoreDNS addon details"
  value = var.enable_coredns_addon ? {
    arn           = aws_eks_addon.coredns[0].arn
    version       = aws_eks_addon.coredns[0].addon_version
    configuration = aws_eks_addon.coredns[0].configuration_values
  } : null
}

output "kube_proxy_addon" {
  description = "kube-proxy addon details"
  value = var.enable_kube_proxy_addon ? {
    arn           = aws_eks_addon.kube_proxy[0].arn
    version       = aws_eks_addon.kube_proxy[0].addon_version
    configuration = aws_eks_addon.kube_proxy[0].configuration_values
  } : null
}

output "ebs_csi_driver_addon" {
  description = "EBS CSI driver addon details"
  value = var.enable_ebs_csi_driver_addon ? {
    arn           = aws_eks_addon.ebs_csi_driver[0].arn
    version       = aws_eks_addon.ebs_csi_driver[0].addon_version
    role_arn      = aws_iam_role.ebs_csi_driver[0].arn
    configuration = aws_eks_addon.ebs_csi_driver[0].configuration_values
  } : null
}

output "efs_csi_driver_addon" {
  description = "EFS CSI driver addon details"
  value = var.enable_efs_csi_driver_addon ? {
    arn           = aws_eks_addon.efs_csi_driver[0].arn
    version       = aws_eks_addon.efs_csi_driver[0].addon_version
    role_arn      = aws_iam_role.efs_csi_driver[0].arn
    configuration = aws_eks_addon.efs_csi_driver[0].configuration_values
  } : null
}

################################################################################
# Cluster Authentication Outputs
################################################################################

output "cluster_auth_token" {
  description = "Token to use for authenticating with the cluster (sensitive)"
  value       = data.aws_eks_cluster_auth.this.token
  sensitive   = true
}

################################################################################
# Kubernetes Provider Configuration
################################################################################

output "kubernetes_provider_config" {
  description = "Configuration block for the Kubernetes provider to connect to this cluster"
  value = {
    host                   = aws_eks_cluster.this.endpoint
    cluster_ca_certificate = base64decode(aws_eks_cluster.this.certificate_authority[0].data)
    token                  = data.aws_eks_cluster_auth.this.token
  }
  sensitive = true
}

################################################################################
# Helper Outputs for IRSA
################################################################################

output "irsa_oidc_provider_arn" {
  description = "OIDC provider ARN for creating IRSA roles"
  value       = aws_iam_openid_connect_provider.eks.arn
}

output "irsa_oidc_issuer" {
  description = "OIDC issuer URL without https:// prefix for use in IAM role trust policies"
  value       = replace(aws_iam_openid_connect_provider.eks.url, "https://", "")
}
