# ADR-002: ArgoCD Over Flux for GitOps

## Status

Accepted

## Date

2024-01-20

## Context

The GitOps Platform requires a GitOps tool to implement continuous deployment from Git repositories to Kubernetes clusters. GitOps is a paradigm where Git serves as the single source of truth for declarative infrastructure and applications.

### Background

- We need to deploy multiple microservices across multiple environments (dev, staging, prod)
- The team has varying levels of Kubernetes experience
- We want to enable self-service deployments for development teams
- Audit trail and visibility into deployments are important
- The organization values having a UI for observability

### Requirements

- Declarative, Git-based deployments
- Support for Helm charts and Kustomize
- Multi-environment support with promotion workflows
- Real-time sync status visibility
- Role-based access control
- Ability to handle 50+ applications
- Active community and long-term viability (CNCF project preferred)

## Decision

We will use **ArgoCD** as our GitOps continuous deployment tool.

### Implementation Details

- Deploy ArgoCD in a dedicated `argocd` namespace
- Use the App of Apps pattern for managing multiple applications
- Configure ApplicationSets for automated application generation
- Implement ArgoCD Projects for multi-tenancy and access control
- Enable SSO integration with corporate identity provider
- Use ArgoCD Image Updater for automated image updates
- Configure notifications for Slack integration

## Consequences

### Positive

- **Intuitive UI**: Web-based dashboard provides real-time visibility into application state, sync status, and resource health
- **Easy adoption**: Visual interface reduces learning curve for teams new to GitOps
- **Powerful visualizations**: Application dependency graphs and resource trees help with troubleshooting
- **Mature project**: CNCF graduated project with large community and ecosystem
- **Multi-tenancy**: ArgoCD Projects enable fine-grained access control
- **ApplicationSets**: Powerful templating for managing many applications
- **Sync windows**: Control when deployments can occur
- **Rollback capability**: Easy one-click rollback through UI

### Negative

- **Resource consumption**: ArgoCD requires more cluster resources than Flux (~500MB RAM for small deployments)
- **Learning curve for advanced features**: While basic usage is simple, advanced features like ApplicationSets require learning
- **Single cluster deployment model**: Each ArgoCD instance manages one cluster (though hub-spoke is possible)
- **UI dependency risk**: Teams may become dependent on UI instead of GitOps principles
- **CRD complexity**: Multiple CRDs to understand (Application, AppProject, ApplicationSet)

### Neutral

- Need to manage ArgoCD itself (upgrades, configuration)
- Requires dedicated namespace and RBAC setup
- Additional component to monitor and secure

## Alternatives Considered

### Alternative 1: Flux CD

**Description**: Flux is a CNCF graduated GitOps tool that uses a controller-based architecture with CRDs.

**Pros**:
- Lighter weight than ArgoCD
- Native multi-tenancy support
- Better suited for platform teams managing many clusters
- Tighter integration with Helm (Helm Controller)
- Image automation built-in
- Can be distributed across namespaces

**Cons**:
- No built-in UI (requires third-party solutions like Weave GitOps)
- Steeper learning curve for developers unfamiliar with Kubernetes
- Less visual feedback on deployment status
- Multiple controllers to manage

**Why not chosen**: The lack of a built-in UI was a significant factor given our team's varying Kubernetes experience levels. The visual feedback and ease of troubleshooting in ArgoCD better matched our needs.

### Alternative 2: Jenkins X

**Description**: Jenkins X is a CI/CD solution for Kubernetes that includes GitOps capabilities.

**Pros**:
- Full CI/CD pipeline, not just CD
- Preview environments for PRs
- ChatOps integration
- Familiar Jenkins concepts for some teams

**Cons**:
- More complex to set up and maintain
- Opinionated about CI/CD workflow
- Heavier resource requirements
- Smaller community compared to ArgoCD/Flux
- Less focused on pure GitOps

**Why not chosen**: We wanted to separate CI and CD concerns. Jenkins X is more opinionated and complex than needed for our GitOps requirements. We prefer using dedicated CI tools with ArgoCD for CD.

### Alternative 3: Rancher Fleet

**Description**: Fleet is a GitOps tool from Rancher focused on managing large numbers of clusters.

**Pros**:
- Designed for massive scale (1M+ clusters)
- Built into Rancher
- Good for edge/IoT use cases

**Cons**:
- Tightly coupled with Rancher ecosystem
- Smaller community
- Less mature for single-cluster use cases

**Why not chosen**: Fleet is optimized for multi-cluster scenarios at massive scale. Our current needs are better served by ArgoCD's balance of features and usability.

## References

- [ArgoCD Documentation](https://argo-cd.readthedocs.io/)
- [ArgoCD GitHub Repository](https://github.com/argoproj/argo-cd)
- [Flux CD Documentation](https://fluxcd.io/docs/)
- [GitOps Principles](https://opengitops.dev/)
- [CNCF GitOps Working Group](https://github.com/cncf/tag-app-delivery/tree/main/gitops-wg)
