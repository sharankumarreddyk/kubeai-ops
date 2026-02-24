# Operational Runbooks

This directory contains operational runbooks for the GitOps Platform. These runbooks provide step-by-step instructions for common operational tasks, incident response, and troubleshooting.

## Runbook Index

| Runbook | Description | Use When |
|---------|-------------|----------|
| [cluster-upgrade.md](cluster-upgrade.md) | EKS cluster and component upgrades | Performing scheduled maintenance |
| [incident-response.md](incident-response.md) | Incident handling procedures | Responding to production incidents |
| [disaster-recovery.md](disaster-recovery.md) | DR procedures and failover | Major outage or data loss scenarios |
| [post-mortem-template.md](post-mortem-template.md) | Post-incident analysis template | After any SEV1/SEV2 incident |
| [scaling-procedures.md](scaling-procedures.md) | Scaling applications and infrastructure | Handling traffic increases |
| [troubleshooting-guide.md](troubleshooting-guide.md) | Common issue diagnosis | Debugging production problems |

## How to Use Runbooks

### Before Starting

1. **Read the entire runbook** before executing any commands
2. **Verify your access** - Ensure you have the necessary permissions
3. **Identify the environment** - Know which cluster/region you're working in
4. **Open communication channels** - Alert relevant teams if needed

### During Execution

1. **Follow steps in order** - Steps are sequenced for safety
2. **Document deviations** - Record any changes from the runbook
3. **Verify each step** - Check expected outputs before proceeding
4. **Take breaks if needed** - Fatigue leads to errors

### After Completion

1. **Verify success criteria** - Run all validation checks
2. **Update documentation** - Note any needed runbook improvements
3. **Communicate completion** - Notify stakeholders
4. **Clean up** - Remove any temporary resources

## Environment Context Commands

Before running any runbook, establish your environment context:

```bash
# Verify current Kubernetes context
kubectl config current-context

# Verify AWS identity
aws sts get-caller-identity

# Check cluster info
kubectl cluster-info

# Verify namespace
kubectl config view --minify | grep namespace
```

## When to Escalate

### Immediate Escalation Required

Escalate immediately when:

- **Data loss** is occurring or imminent
- **Security breach** is suspected
- **Multiple services** are affected
- **Customer impact** exceeds 5 minutes for SEV1 services
- **Runbook steps are failing** and you don't know why
- **You're unsure** about the next step

### Escalation Path

```
Level 1: On-Call Engineer
    |
    v
Level 2: Platform Team Lead
    |
    v
Level 3: Engineering Manager
    |
    v
Level 4: VP of Engineering / CTO
```

### Escalation Contact Information

| Level | Contact Method | Response Time |
|-------|---------------|---------------|
| L1 On-Call | PagerDuty | 5 minutes |
| L2 Team Lead | Slack #platform-escalation | 15 minutes |
| L3 Engineering Manager | Phone tree | 30 minutes |
| L4 Executive | Emergency hotline | 1 hour |

### What to Include When Escalating

1. **Incident summary** - One sentence description
2. **Current impact** - What's broken, who's affected
3. **Timeline** - When it started, what's been tried
4. **Your hypothesis** - What you think is wrong
5. **What you need** - Specific help required

## Runbook Maintenance

### Contributing Updates

1. Create a branch: `docs/runbook-update-<topic>`
2. Make changes with clear commit messages
3. Submit PR with description of changes
4. Get review from platform team member
5. Merge after approval

### Review Schedule

- **Quarterly**: Review all runbooks for accuracy
- **After incidents**: Update relevant runbooks with lessons learned
- **On infrastructure changes**: Update affected procedures

### Version Control

All runbooks are version controlled. Check the git history for previous versions:

```bash
git log --oneline docs/runbooks/<runbook-name>.md
```

## Quick Reference

### Common kubectl Commands

```bash
# Get all pods with status
kubectl get pods -A -o wide

# Describe a problematic pod
kubectl describe pod <pod-name> -n <namespace>

# Get recent events
kubectl get events --sort-by='.lastTimestamp' -A

# Check resource usage
kubectl top pods -A
kubectl top nodes
```

### Common AWS Commands

```bash
# Check EKS cluster status
aws eks describe-cluster --name <cluster-name> --query 'cluster.status'

# List node groups
aws eks list-nodegroups --cluster-name <cluster-name>

# Check RDS status
aws rds describe-db-instances --query 'DBInstances[*].[DBInstanceIdentifier,DBInstanceStatus]'
```

### Useful Aliases

Add to your shell profile:

```bash
alias k='kubectl'
alias kgp='kubectl get pods'
alias kgs='kubectl get svc'
alias kgn='kubectl get nodes'
alias kd='kubectl describe'
alias kl='kubectl logs'
alias kx='kubectl exec -it'
```
