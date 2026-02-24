################################################################################
# Node IAM Role
################################################################################

resource "aws_iam_role" "node" {
  name = "${local.cluster_name}-node-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = "ec2.${local.dns_suffix}"
        }
        Action = "sts:AssumeRole"
      }
    ]
  })

  tags = merge(
    var.tags,
    {
      Name = "${local.cluster_name}-node-role"
    }
  )
}

resource "aws_iam_role_policy_attachment" "node_AmazonEKSWorkerNodePolicy" {
  policy_arn = "arn:${local.partition}:iam::aws:policy/AmazonEKSWorkerNodePolicy"
  role       = aws_iam_role.node.name
}

resource "aws_iam_role_policy_attachment" "node_AmazonEKS_CNI_Policy" {
  policy_arn = "arn:${local.partition}:iam::aws:policy/AmazonEKS_CNI_Policy"
  role       = aws_iam_role.node.name
}

resource "aws_iam_role_policy_attachment" "node_AmazonEC2ContainerRegistryReadOnly" {
  policy_arn = "arn:${local.partition}:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly"
  role       = aws_iam_role.node.name
}

resource "aws_iam_role_policy_attachment" "node_AmazonSSMManagedInstanceCore" {
  count = var.enable_ssm_access ? 1 : 0

  policy_arn = "arn:${local.partition}:iam::aws:policy/AmazonSSMManagedInstanceCore"
  role       = aws_iam_role.node.name
}

# Additional node policies
resource "aws_iam_role_policy_attachment" "node_additional" {
  for_each = toset(var.node_additional_policies)

  policy_arn = each.value
  role       = aws_iam_role.node.name
}

################################################################################
# Node Instance Profile
################################################################################

resource "aws_iam_instance_profile" "node" {
  name = "${local.cluster_name}-node-instance-profile"
  role = aws_iam_role.node.name

  tags = merge(
    var.tags,
    {
      Name = "${local.cluster_name}-node-instance-profile"
    }
  )
}

################################################################################
# Launch Template
################################################################################

resource "aws_launch_template" "node" {
  for_each = var.node_groups

  name        = "${local.cluster_name}-${each.key}-lt"
  description = "Launch template for EKS node group ${each.key}"

  update_default_version = true

  block_device_mappings {
    device_name = "/dev/xvda"

    ebs {
      volume_size           = try(each.value.disk_size, var.default_node_group_disk_size)
      volume_type           = try(each.value.disk_type, var.default_node_group_disk_type)
      iops                  = try(each.value.disk_iops, null)
      throughput            = try(each.value.disk_throughput, null)
      encrypted             = true
      kms_key_id            = var.create_kms_key ? aws_kms_key.eks[0].arn : var.node_disk_kms_key_id
      delete_on_termination = true
    }
  }

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = var.node_metadata_options.http_tokens
    http_put_response_hop_limit = var.node_metadata_options.http_put_response_hop_limit
    instance_metadata_tags      = "enabled"
  }

  monitoring {
    enabled = var.enable_node_detailed_monitoring
  }

  network_interfaces {
    associate_public_ip_address = try(each.value.associate_public_ip_address, false)
    security_groups             = concat([aws_security_group.node.id], try(each.value.additional_security_group_ids, []))
    delete_on_termination       = true
  }

  dynamic "tag_specifications" {
    for_each = ["instance", "volume", "network-interface"]
    content {
      resource_type = tag_specifications.value

      tags = merge(
        var.tags,
        {
          Name                                        = "${local.cluster_name}-${each.key}-node"
          "kubernetes.io/cluster/${local.cluster_name}" = "owned"
        },
        try(each.value.tags, {})
      )
    }
  }

  user_data = base64encode(try(each.value.user_data, local.default_user_data))

  tags = merge(
    var.tags,
    {
      Name = "${local.cluster_name}-${each.key}-lt"
    }
  )

  lifecycle {
    create_before_destroy = true
  }
}

locals {
  default_user_data = <<-EOT
    #!/bin/bash
    set -o xtrace
    /etc/eks/bootstrap.sh ${local.cluster_name} ${var.bootstrap_extra_args}
  EOT
}

################################################################################
# Managed Node Groups
################################################################################

resource "aws_eks_node_group" "this" {
  for_each = var.node_groups

  cluster_name    = aws_eks_cluster.this.name
  node_group_name = each.key
  node_role_arn   = aws_iam_role.node.arn
  subnet_ids      = try(each.value.subnet_ids, var.node_group_subnet_ids, var.subnet_ids)

  ami_type        = try(each.value.ami_type, var.default_node_group_ami_type)
  capacity_type   = try(each.value.capacity_type, var.default_node_group_capacity_type)
  instance_types  = try(each.value.instance_types, var.default_node_group_instance_types)
  disk_size       = null # Managed via launch template

  launch_template {
    id      = aws_launch_template.node[each.key].id
    version = aws_launch_template.node[each.key].latest_version
  }

  scaling_config {
    desired_size = try(each.value.desired_size, var.default_node_group_desired_size)
    max_size     = try(each.value.max_size, var.default_node_group_max_size)
    min_size     = try(each.value.min_size, var.default_node_group_min_size)
  }

  update_config {
    max_unavailable_percentage = try(each.value.max_unavailable_percentage, var.default_node_group_max_unavailable_percentage)
  }

  labels = merge(
    var.default_node_group_labels,
    try(each.value.labels, {})
  )

  dynamic "taint" {
    for_each = try(each.value.taints, [])
    content {
      key    = taint.value.key
      value  = try(taint.value.value, null)
      effect = taint.value.effect
    }
  }

  tags = merge(
    var.tags,
    {
      Name = "${local.cluster_name}-${each.key}"
    },
    try(each.value.tags, {})
  )

  lifecycle {
    ignore_changes = [
      scaling_config[0].desired_size,
    ]
    create_before_destroy = true
  }

  depends_on = [
    aws_iam_role_policy_attachment.node_AmazonEKSWorkerNodePolicy,
    aws_iam_role_policy_attachment.node_AmazonEKS_CNI_Policy,
    aws_iam_role_policy_attachment.node_AmazonEC2ContainerRegistryReadOnly,
  ]

  timeouts {
    create = var.node_group_timeouts.create
    update = var.node_group_timeouts.update
    delete = var.node_group_timeouts.delete
  }
}

################################################################################
# Fargate Profiles (Optional)
################################################################################

resource "aws_eks_fargate_profile" "this" {
  for_each = var.fargate_profiles

  cluster_name           = aws_eks_cluster.this.name
  fargate_profile_name   = each.key
  pod_execution_role_arn = aws_iam_role.fargate[0].arn
  subnet_ids             = try(each.value.subnet_ids, var.node_group_subnet_ids, var.subnet_ids)

  dynamic "selector" {
    for_each = each.value.selectors
    content {
      namespace = selector.value.namespace
      labels    = try(selector.value.labels, null)
    }
  }

  tags = merge(
    var.tags,
    {
      Name = "${local.cluster_name}-${each.key}-fargate"
    },
    try(each.value.tags, {})
  )

  timeouts {
    create = var.fargate_profile_timeouts.create
    delete = var.fargate_profile_timeouts.delete
  }
}

################################################################################
# Fargate IAM Role
################################################################################

resource "aws_iam_role" "fargate" {
  count = length(var.fargate_profiles) > 0 ? 1 : 0

  name = "${local.cluster_name}-fargate-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = "eks-fargate-pods.${local.dns_suffix}"
        }
        Action = "sts:AssumeRole"
        Condition = {
          ArnLike = {
            "aws:SourceArn" = "arn:${local.partition}:eks:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:fargateprofile/${local.cluster_name}/*"
          }
        }
      }
    ]
  })

  tags = merge(
    var.tags,
    {
      Name = "${local.cluster_name}-fargate-role"
    }
  )
}

resource "aws_iam_role_policy_attachment" "fargate_AmazonEKSFargatePodExecutionRolePolicy" {
  count = length(var.fargate_profiles) > 0 ? 1 : 0

  policy_arn = "arn:${local.partition}:iam::aws:policy/AmazonEKSFargatePodExecutionRolePolicy"
  role       = aws_iam_role.fargate[0].name
}
