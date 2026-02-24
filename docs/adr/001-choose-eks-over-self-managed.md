# ADR-001: Choose EKS Over Self-Managed Kubernetes

## Status

Accepted

## Date

2024-01-15

## Context

The GitOps Platform requires a Kubernetes cluster to orchestrate containerized microservices. The team needed to decide between:

1. Managing Kubernetes infrastructure ourselves (self-managed)
2. Using a managed Kubernetes service from a cloud provider

### Background

- The platform will run production workloads requiring high availability
- The team has limited Kubernetes infrastructure expertise
- Time-to-market is a priority
- The organization already has an AWS enterprise agreement
- Expected initial workload: 5-10 microservices, scaling to 50+ over 2 years

### Requirements

- 99.9% uptime SLA for the control plane
- Support for multi-AZ deployments
- Integration with existing AWS services (RDS, S3, IAM)
- Automatic security patching for control plane components
- Support for Kubernetes versions within 2 minor versions of latest

## Decision

We will use **Amazon Elastic Kubernetes Service (EKS)** as our Kubernetes platform.

### Implementation Details

- Use EKS managed node groups for worker nodes
- Deploy across 3 availability zones for high availability
- Enable control plane logging to CloudWatch
- Use AWS Load Balancer Controller for ingress
- Integrate with AWS IAM for service account authentication (IRSA)
- Use Karpenter for intelligent node autoscaling

## Consequences

### Positive

- **Reduced operational overhead**: AWS manages control plane availability, upgrades, and patching
- **High availability by default**: Multi-AZ control plane with 99.95% SLA
- **Deep AWS integration**: Native support for IAM, VPC, ALB, and other AWS services
- **Security**: Control plane is automatically patched for security vulnerabilities
- **Compliance**: EKS is compliant with SOC, PCI, HIPAA, and other standards
- **Support**: Access to AWS enterprise support for Kubernetes issues
- **Managed add-ons**: Core components (CoreDNS, kube-proxy, VPC CNI) managed by AWS

### Negative

- **Cost**: EKS control plane costs $0.10/hour (~$73/month) per cluster
- **Vendor lock-in**: Deep integration with AWS-specific features reduces portability
- **Upgrade lag**: EKS may be 1-2 months behind upstream Kubernetes releases
- **Limited customization**: Cannot customize control plane components
- **Region limitations**: Some features may not be available in all AWS regions

### Neutral

- Need to learn AWS-specific Kubernetes concepts (IRSA, AWS CNI, etc.)
- Must use AWS networking constructs (VPC, subnets, security groups)
- Requires AWS credentials and IAM management

## Alternatives Considered

### Alternative 1: Self-Managed Kubernetes (kubeadm/kops)

**Description**: Deploy and manage Kubernetes clusters ourselves using tools like kubeadm or kops.

**Pros**:
- Full control over all components
- No managed service costs
- Latest Kubernetes versions immediately available
- Multi-cloud or hybrid-cloud flexibility

**Cons**:
- Significant operational burden for control plane management
- Requires deep Kubernetes expertise
- Manual security patching and upgrades
- No SLA for control plane availability
- Need to implement HA ourselves

**Why not chosen**: The operational overhead and expertise required would slow down delivery and increase risk. The team should focus on application development, not infrastructure management.

### Alternative 2: Google Kubernetes Engine (GKE)

**Description**: Use Google Cloud's managed Kubernetes service.

**Pros**:
- Excellent Kubernetes experience (Google created Kubernetes)
- GKE Autopilot for serverless Kubernetes
- Generally ahead of other providers on Kubernetes features
- Competitive pricing

**Cons**:
- Would require multi-cloud infrastructure
- No existing relationship with Google Cloud
- Migration of existing AWS workloads needed
- Different IAM and networking model

**Why not chosen**: The organization has an existing AWS enterprise agreement and significant investment in AWS infrastructure. Moving to GKE would require managing multi-cloud complexity.

### Alternative 3: Azure Kubernetes Service (AKS)

**Description**: Use Microsoft Azure's managed Kubernetes service.

**Pros**:
- Free control plane (only pay for worker nodes)
- Good integration with Azure DevOps
- Strong enterprise features
- Competitive with EKS on features

**Cons**:
- Would require Azure infrastructure
- Different cloud provider expertise needed
- Less mature than EKS for advanced use cases at the time of evaluation

**Why not chosen**: Similar to GKE, would require multi-cloud management. The organization's AWS investment made EKS the natural choice.

## References

- [Amazon EKS Documentation](https://docs.aws.amazon.com/eks/)
- [EKS Best Practices Guide](https://aws.github.io/aws-eks-best-practices/)
- [EKS Pricing](https://aws.amazon.com/eks/pricing/)
- [Kubernetes Release History](https://kubernetes.io/releases/)
