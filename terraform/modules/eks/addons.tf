################################################################################
# EKS Addons Data Sources
################################################################################

data "aws_eks_addon_version" "vpc_cni" {
  count = var.enable_vpc_cni_addon ? 1 : 0

  addon_name         = "vpc-cni"
  kubernetes_version = aws_eks_cluster.this.version
  most_recent        = var.addon_most_recent_versions
}

data "aws_eks_addon_version" "coredns" {
  count = var.enable_coredns_addon ? 1 : 0

  addon_name         = "coredns"
  kubernetes_version = aws_eks_cluster.this.version
  most_recent        = var.addon_most_recent_versions
}

data "aws_eks_addon_version" "kube_proxy" {
  count = var.enable_kube_proxy_addon ? 1 : 0

  addon_name         = "kube-proxy"
  kubernetes_version = aws_eks_cluster.this.version
  most_recent        = var.addon_most_recent_versions
}

data "aws_eks_addon_version" "ebs_csi_driver" {
  count = var.enable_ebs_csi_driver_addon ? 1 : 0

  addon_name         = "aws-ebs-csi-driver"
  kubernetes_version = aws_eks_cluster.this.version
  most_recent        = var.addon_most_recent_versions
}

data "aws_eks_addon_version" "efs_csi_driver" {
  count = var.enable_efs_csi_driver_addon ? 1 : 0

  addon_name         = "aws-efs-csi-driver"
  kubernetes_version = aws_eks_cluster.this.version
  most_recent        = var.addon_most_recent_versions
}

################################################################################
# VPC CNI Addon with IRSA
################################################################################

resource "aws_iam_role" "vpc_cni" {
  count = var.enable_vpc_cni_addon ? 1 : 0

  name = "${local.cluster_name}-vpc-cni-irsa"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Federated = aws_iam_openid_connect_provider.eks.arn
        }
        Action = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "${replace(aws_iam_openid_connect_provider.eks.url, "https://", "")}:sub" = "system:serviceaccount:kube-system:aws-node"
            "${replace(aws_iam_openid_connect_provider.eks.url, "https://", "")}:aud" = "sts.${local.dns_suffix}"
          }
        }
      }
    ]
  })

  tags = merge(
    var.tags,
    {
      Name = "${local.cluster_name}-vpc-cni-irsa"
    }
  )
}

resource "aws_iam_role_policy_attachment" "vpc_cni" {
  count = var.enable_vpc_cni_addon ? 1 : 0

  policy_arn = "arn:${local.partition}:iam::aws:policy/AmazonEKS_CNI_Policy"
  role       = aws_iam_role.vpc_cni[0].name
}

# Additional IPv6 policy for VPC CNI if using IPv6
resource "aws_iam_role_policy" "vpc_cni_ipv6" {
  count = var.enable_vpc_cni_addon && var.cluster_ip_family == "ipv6" ? 1 : 0

  name = "${local.cluster_name}-vpc-cni-ipv6"
  role = aws_iam_role.vpc_cni[0].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "ec2:AssignIpv6Addresses",
          "ec2:DescribeInstances",
          "ec2:DescribeTags",
          "ec2:DescribeNetworkInterfaces",
          "ec2:DescribeInstanceTypes"
        ]
        Resource = "*"
      }
    ]
  })
}

resource "aws_eks_addon" "vpc_cni" {
  count = var.enable_vpc_cni_addon ? 1 : 0

  cluster_name             = aws_eks_cluster.this.name
  addon_name               = "vpc-cni"
  addon_version            = coalesce(var.vpc_cni_addon_version, data.aws_eks_addon_version.vpc_cni[0].version)
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"
  service_account_role_arn = aws_iam_role.vpc_cni[0].arn

  configuration_values = var.vpc_cni_configuration_values

  tags = merge(
    var.tags,
    {
      Name = "${local.cluster_name}-vpc-cni"
    }
  )

  depends_on = [
    aws_eks_node_group.this,
  ]

  timeouts {
    create = var.addon_timeouts.create
    update = var.addon_timeouts.update
    delete = var.addon_timeouts.delete
  }
}

################################################################################
# CoreDNS Addon
################################################################################

resource "aws_eks_addon" "coredns" {
  count = var.enable_coredns_addon ? 1 : 0

  cluster_name             = aws_eks_cluster.this.name
  addon_name               = "coredns"
  addon_version            = coalesce(var.coredns_addon_version, data.aws_eks_addon_version.coredns[0].version)
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"

  configuration_values = var.coredns_configuration_values

  tags = merge(
    var.tags,
    {
      Name = "${local.cluster_name}-coredns"
    }
  )

  depends_on = [
    aws_eks_node_group.this,
  ]

  timeouts {
    create = var.addon_timeouts.create
    update = var.addon_timeouts.update
    delete = var.addon_timeouts.delete
  }
}

################################################################################
# kube-proxy Addon
################################################################################

resource "aws_eks_addon" "kube_proxy" {
  count = var.enable_kube_proxy_addon ? 1 : 0

  cluster_name             = aws_eks_cluster.this.name
  addon_name               = "kube-proxy"
  addon_version            = coalesce(var.kube_proxy_addon_version, data.aws_eks_addon_version.kube_proxy[0].version)
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"

  configuration_values = var.kube_proxy_configuration_values

  tags = merge(
    var.tags,
    {
      Name = "${local.cluster_name}-kube-proxy"
    }
  )

  depends_on = [
    aws_eks_node_group.this,
  ]

  timeouts {
    create = var.addon_timeouts.create
    update = var.addon_timeouts.update
    delete = var.addon_timeouts.delete
  }
}

################################################################################
# EBS CSI Driver Addon with IRSA
################################################################################

resource "aws_iam_role" "ebs_csi_driver" {
  count = var.enable_ebs_csi_driver_addon ? 1 : 0

  name = "${local.cluster_name}-ebs-csi-driver-irsa"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Federated = aws_iam_openid_connect_provider.eks.arn
        }
        Action = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "${replace(aws_iam_openid_connect_provider.eks.url, "https://", "")}:sub" = "system:serviceaccount:kube-system:ebs-csi-controller-sa"
            "${replace(aws_iam_openid_connect_provider.eks.url, "https://", "")}:aud" = "sts.${local.dns_suffix}"
          }
        }
      }
    ]
  })

  tags = merge(
    var.tags,
    {
      Name = "${local.cluster_name}-ebs-csi-driver-irsa"
    }
  )
}

resource "aws_iam_role_policy_attachment" "ebs_csi_driver" {
  count = var.enable_ebs_csi_driver_addon ? 1 : 0

  policy_arn = "arn:${local.partition}:iam::aws:policy/service-role/AmazonEBSCSIDriverPolicy"
  role       = aws_iam_role.ebs_csi_driver[0].name
}

# KMS policy for EBS CSI driver if using encrypted volumes
resource "aws_iam_role_policy" "ebs_csi_driver_kms" {
  count = var.enable_ebs_csi_driver_addon && var.ebs_csi_driver_kms_key_arn != null ? 1 : 0

  name = "${local.cluster_name}-ebs-csi-driver-kms"
  role = aws_iam_role.ebs_csi_driver[0].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "kms:CreateGrant",
          "kms:ListGrants",
          "kms:RevokeGrant"
        ]
        Resource = [var.ebs_csi_driver_kms_key_arn]
        Condition = {
          Bool = {
            "kms:GrantIsForAWSResource" = "true"
          }
        }
      },
      {
        Effect = "Allow"
        Action = [
          "kms:Encrypt",
          "kms:Decrypt",
          "kms:ReEncrypt*",
          "kms:GenerateDataKey*",
          "kms:DescribeKey"
        ]
        Resource = [var.ebs_csi_driver_kms_key_arn]
      }
    ]
  })
}

resource "aws_eks_addon" "ebs_csi_driver" {
  count = var.enable_ebs_csi_driver_addon ? 1 : 0

  cluster_name             = aws_eks_cluster.this.name
  addon_name               = "aws-ebs-csi-driver"
  addon_version            = coalesce(var.ebs_csi_driver_addon_version, data.aws_eks_addon_version.ebs_csi_driver[0].version)
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"
  service_account_role_arn = aws_iam_role.ebs_csi_driver[0].arn

  configuration_values = var.ebs_csi_driver_configuration_values

  tags = merge(
    var.tags,
    {
      Name = "${local.cluster_name}-ebs-csi-driver"
    }
  )

  depends_on = [
    aws_eks_node_group.this,
  ]

  timeouts {
    create = var.addon_timeouts.create
    update = var.addon_timeouts.update
    delete = var.addon_timeouts.delete
  }
}

################################################################################
# EFS CSI Driver Addon with IRSA (Optional)
################################################################################

resource "aws_iam_role" "efs_csi_driver" {
  count = var.enable_efs_csi_driver_addon ? 1 : 0

  name = "${local.cluster_name}-efs-csi-driver-irsa"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Federated = aws_iam_openid_connect_provider.eks.arn
        }
        Action = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "${replace(aws_iam_openid_connect_provider.eks.url, "https://", "")}:sub" = "system:serviceaccount:kube-system:efs-csi-controller-sa"
            "${replace(aws_iam_openid_connect_provider.eks.url, "https://", "")}:aud" = "sts.${local.dns_suffix}"
          }
        }
      }
    ]
  })

  tags = merge(
    var.tags,
    {
      Name = "${local.cluster_name}-efs-csi-driver-irsa"
    }
  )
}

resource "aws_iam_role_policy_attachment" "efs_csi_driver" {
  count = var.enable_efs_csi_driver_addon ? 1 : 0

  policy_arn = "arn:${local.partition}:iam::aws:policy/service-role/AmazonEFSCSIDriverPolicy"
  role       = aws_iam_role.efs_csi_driver[0].name
}

resource "aws_eks_addon" "efs_csi_driver" {
  count = var.enable_efs_csi_driver_addon ? 1 : 0

  cluster_name             = aws_eks_cluster.this.name
  addon_name               = "aws-efs-csi-driver"
  addon_version            = coalesce(var.efs_csi_driver_addon_version, data.aws_eks_addon_version.efs_csi_driver[0].version)
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"
  service_account_role_arn = aws_iam_role.efs_csi_driver[0].arn

  configuration_values = var.efs_csi_driver_configuration_values

  tags = merge(
    var.tags,
    {
      Name = "${local.cluster_name}-efs-csi-driver"
    }
  )

  depends_on = [
    aws_eks_node_group.this,
  ]

  timeouts {
    create = var.addon_timeouts.create
    update = var.addon_timeouts.update
    delete = var.addon_timeouts.delete
  }
}

################################################################################
# Pod Identity Agent Addon (for EKS Pod Identity)
################################################################################

resource "aws_eks_addon" "pod_identity_agent" {
  count = var.enable_pod_identity_agent_addon ? 1 : 0

  cluster_name             = aws_eks_cluster.this.name
  addon_name               = "eks-pod-identity-agent"
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"

  tags = merge(
    var.tags,
    {
      Name = "${local.cluster_name}-pod-identity-agent"
    }
  )

  depends_on = [
    aws_eks_node_group.this,
  ]

  timeouts {
    create = var.addon_timeouts.create
    update = var.addon_timeouts.update
    delete = var.addon_timeouts.delete
  }
}
