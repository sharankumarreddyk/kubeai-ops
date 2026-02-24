# ADR-006: Security Approach

## Status

Accepted

## Date

2024-02-20

## Context

The GitOps Platform requires a comprehensive security strategy to protect against threats at multiple layers. As a platform running sensitive workloads in Kubernetes, we need to address container security, network security, access control, and compliance requirements.

### Background

- Platform will handle sensitive business data
- Compliance requirements include SOC 2 and potential PCI-DSS
- Multiple teams will have access to different namespaces
- Need to balance security with developer productivity
- Attacks are increasingly targeting Kubernetes infrastructure
- Supply chain security is a growing concern

### Requirements

- Defense in depth (multiple security layers)
- Least privilege access for all components
- Network segmentation between services
- Container runtime security
- Secret management
- Audit logging for compliance
- Vulnerability scanning
- Policy enforcement
- No single point of security failure

## Decision

We will implement a **defense in depth security strategy** using:

1. **Pod Security Standards (PSS)** for container security
2. **Network Policies** for network segmentation
3. **Role-Based Access Control (RBAC)** for authorization
4. **OPA Gatekeeper** for policy enforcement
5. **External Secrets Operator** for secret management
6. **Trivy** for vulnerability scanning

### Implementation Details

**Pod Security Standards (PSS)**:
```yaml
# Namespace labels for PSS enforcement
pod-security.kubernetes.io/enforce: restricted
pod-security.kubernetes.io/audit: restricted
pod-security.kubernetes.io/warn: restricted
```

Levels applied:
- `restricted`: Production namespaces
- `baseline`: Development namespaces
- `privileged`: System namespaces only (with justification)

**Network Policies**:
- Default deny all ingress/egress per namespace
- Explicit allow rules for required communication
- Namespace isolation by default

Example default deny:
```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: default-deny-all
spec:
  podSelector: {}
  policyTypes:
    - Ingress
    - Egress
```

**RBAC Strategy**:
- Namespace-scoped roles for application teams
- Cluster roles only for platform team
- Service accounts with minimal permissions
- No cluster-admin for regular users

**OPA Gatekeeper Policies**:
- Required labels on all resources
- Approved container registries only
- Resource limits required
- No privileged containers
- No hostPath mounts
- Image tag restrictions (no `latest`)

**Secret Management**:
- External Secrets Operator syncs from AWS Secrets Manager
- No secrets stored in Git
- Automatic rotation support
- Audit logging of secret access

**Vulnerability Scanning**:
- Trivy scans in CI/CD pipeline
- Block deployments with critical CVEs
- Daily scans of running containers
- SBOM generation for supply chain security

## Consequences

### Positive

- **Multiple security layers**: Compromise of one layer doesn't mean full compromise
- **Compliance ready**: Meets SOC 2 and PCI-DSS control requirements
- **Kubernetes-native**: Uses built-in and well-supported security features
- **Policy as code**: Security policies are versioned and auditable
- **Shift left**: Security issues caught early in development
- **Least privilege**: Minimal permissions reduce blast radius
- **Audit trail**: Comprehensive logging for incident investigation

### Negative

- **Operational overhead**: Multiple security tools to manage
- **Developer friction**: Strict policies may slow initial development
- **Learning curve**: Teams need to understand PSS, Network Policies, RBAC
- **False positives**: Vulnerability scanners may flag non-issues
- **Complexity**: Debugging denied requests requires understanding multiple systems
- **Performance**: Network policies add some latency

### Neutral

- Need to maintain exception processes for legitimate edge cases
- Regular security reviews required
- Ongoing policy tuning based on feedback

## Alternatives Considered

### Alternative 1: Service Mesh Only (Istio/Linkerd)

**Description**: Rely on a service mesh for all security (mTLS, authorization policies).

**Pros**:
- Unified security model
- Application-transparent mTLS
- Rich authorization policies
- Traffic observability

**Cons**:
- Doesn't address container security
- Complex to operate
- Resource overhead
- Doesn't prevent pod-level attacks
- Still need RBAC and PSS

**Why not chosen**: A service mesh provides excellent network security but doesn't address container security, RBAC, or policy enforcement. It's complementary to our approach, not a replacement. We may add a service mesh later for additional capabilities.

### Alternative 2: External WAF/Firewall Only

**Description**: Rely on external network security (AWS WAF, Network Firewall) without in-cluster security.

**Pros**:
- Centralized security management
- Protects against external threats
- Managed service, less operational burden
- Works at network edge

**Cons**:
- No east-west traffic protection
- Doesn't address container security
- No pod-level isolation
- Blind to Kubernetes-specific attacks

**Why not chosen**: External security only protects the perimeter. Once an attacker is inside the cluster, there's no defense. Defense in depth requires security at every layer.

### Alternative 3: Commercial Security Platform (Aqua, Sysdig, Prisma)

**Description**: Use a commercial Kubernetes security platform.

**Pros**:
- Comprehensive feature set
- Professional support
- Continuous updates for new threats
- Compliance reporting
- Runtime protection
- Image scanning included

**Cons**:
- Significant cost ($50-200k+ annually)
- Vendor lock-in
- May duplicate Kubernetes-native features
- Additional agents to run

**Why not chosen**: While these platforms offer excellent capabilities, the cost was prohibitive for our current stage. We can achieve our security requirements with open-source tools. We may revisit commercial options as we scale and have more complex requirements.

### Alternative 4: Minimal Security (RBAC Only)

**Description**: Rely primarily on RBAC and basic Kubernetes security.

**Pros**:
- Minimal operational overhead
- Simple to understand
- No additional tools

**Cons**:
- Single layer of defense
- No network segmentation
- No container security enforcement
- No policy enforcement
- Insufficient for compliance

**Why not chosen**: RBAC alone is insufficient for modern security requirements. Without network policies, any compromised pod can communicate with any other pod. Without PSS, containers can run with excessive privileges.

## References

- [Kubernetes Pod Security Standards](https://kubernetes.io/docs/concepts/security/pod-security-standards/)
- [Kubernetes Network Policies](https://kubernetes.io/docs/concepts/services-networking/network-policies/)
- [OPA Gatekeeper](https://open-policy-agent.github.io/gatekeeper/)
- [External Secrets Operator](https://external-secrets.io/)
- [Trivy Documentation](https://aquasecurity.github.io/trivy/)
- [NIST Kubernetes Security Guidelines](https://csrc.nist.gov/publications/detail/sp/800-190/final)
- [CIS Kubernetes Benchmark](https://www.cisecurity.org/benchmark/kubernetes)
- [CNCF Security Whitepaper](https://github.com/cncf/tag-security/blob/main/security-whitepaper/CNCF_cloud-native-security-whitepaper-May2022.pdf)
