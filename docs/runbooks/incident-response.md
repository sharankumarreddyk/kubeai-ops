# Incident Response Runbook

This runbook defines the incident response process for the GitOps Platform, including severity definitions, response procedures, and communication guidelines.

## Table of Contents

1. [Incident Severity Definitions](#incident-severity-definitions)
2. [Response Time SLAs](#response-time-slas)
3. [Incident Commander Role](#incident-commander-role)
4. [Communication Templates](#communication-templates)
5. [Escalation Paths](#escalation-paths)
6. [Status Page Updates](#status-page-updates)
7. [Post-Incident Actions](#post-incident-actions)

---

## Incident Severity Definitions

### SEV1 - Critical

**Definition:** Complete service outage or severe degradation affecting all users.

**Examples:**
- Production environment completely down
- Data breach or security incident
- Complete loss of customer data access
- Payment processing failure
- All API endpoints returning errors

**Indicators:**
- Error rate > 50%
- Availability < 95%
- All synthetic checks failing
- Customer-reported widespread outage

### SEV2 - High

**Definition:** Major feature unavailable or significant degradation affecting many users.

**Examples:**
- Single critical service down (auth, payments)
- Performance degradation > 3x normal latency
- Partial data loss or corruption
- Integration with critical third-party failing
- Database read replicas down

**Indicators:**
- Error rate 10-50%
- Availability 95-99%
- Multiple customer complaints
- Key business metrics impacted

### SEV3 - Medium

**Definition:** Minor feature unavailable or degradation affecting some users.

**Examples:**
- Non-critical service degraded
- Intermittent errors for subset of users
- Background job failures
- Minor UI/UX issues
- Single region degraded (multi-region setup)

**Indicators:**
- Error rate 1-10%
- Availability 99-99.9%
- Isolated customer reports
- Non-critical metrics impacted

### SEV4 - Low

**Definition:** Minor issue with minimal impact, no immediate action required.

**Examples:**
- Cosmetic issues
- Documentation errors
- Internal tooling issues
- Performance regression in non-critical paths
- Warning alerts not affecting users

**Indicators:**
- Error rate < 1%
- No customer impact
- Internal only
- Can wait for business hours

---

## Response Time SLAs

| Severity | Acknowledge | First Update | Resolution Target |
|----------|-------------|--------------|-------------------|
| SEV1 | 5 minutes | 15 minutes | 1 hour |
| SEV2 | 15 minutes | 30 minutes | 4 hours |
| SEV3 | 1 hour | 2 hours | 24 hours |
| SEV4 | 4 hours | 8 hours | 1 week |

### Response Time Definitions

- **Acknowledge:** Time from alert to first human response
- **First Update:** Time to first status communication
- **Resolution Target:** Time to restore service (not necessarily root cause fix)

---

## Incident Commander Role

### Responsibilities

The Incident Commander (IC) is responsible for:

1. **Coordinating response** - Directing the incident response effort
2. **Communication** - Ensuring stakeholders are informed
3. **Decision making** - Making time-critical decisions
4. **Delegation** - Assigning tasks to responders
5. **Documentation** - Ensuring incident is properly recorded
6. **Escalation** - Engaging additional resources as needed

### IC Checklist

```markdown
## Incident Commander Checklist

### Initial Response (First 5 minutes)
- [ ] Acknowledge the incident in PagerDuty
- [ ] Join incident channel (#incident-YYYYMMDD-brief-desc)
- [ ] Announce IC role: "I am the Incident Commander for this incident"
- [ ] Assess initial severity
- [ ] Page additional responders if needed

### Investigation Phase (5-30 minutes)
- [ ] Establish communication rhythm (updates every 15 min for SEV1/2)
- [ ] Assign roles: Communications Lead, Technical Lead
- [ ] Create incident document from template
- [ ] Start timeline documentation
- [ ] Post first external status update (if SEV1/2)

### Mitigation Phase
- [ ] Review proposed mitigations
- [ ] Approve/reject mitigation actions
- [ ] Monitor mitigation effectiveness
- [ ] Update stakeholders on progress
- [ ] Decide on escalation if needed

### Resolution Phase
- [ ] Confirm service restored
- [ ] Verify with monitoring/alerts
- [ ] Update status page to resolved
- [ ] Send resolution communication
- [ ] Schedule post-mortem (SEV1/2)
- [ ] Hand off to owner for follow-up items
```

### IC Communication Phrases

Use clear, standard phrases:

| Situation | Phrase |
|-----------|--------|
| Taking command | "I am taking over as Incident Commander" |
| Assigning tasks | "[Name], please [specific task] and report back in [time]" |
| Requesting status | "Can I get a status update on [topic]?" |
| Making decisions | "We are going to [action]. Any strong objections?" |
| Escalating | "I am escalating to [person/team] because [reason]" |
| Handing off | "I am handing IC role to [name]" |

---

## Communication Templates

### Initial Internal Alert

```markdown
:rotating_light: **INCIDENT DECLARED - [SEV1/2/3/4]** :rotating_light:

**Summary:** [One line description]
**Impact:** [Who/what is affected]
**Status:** Investigating

**IC:** @[IC Name]
**Incident Channel:** #incident-YYYYMMDD-brief-desc
**Status Page:** [Link]

@[team-handle] - Please join the incident channel if you can assist.
```

### Status Update (Internal)

```markdown
**Incident Update - [Time]**

**Status:** [Investigating/Identified/Mitigating/Resolved]
**Current Impact:** [Description]
**Actions Taken:**
- [Action 1]
- [Action 2]

**Next Steps:**
- [Step 1] (Owner: @name, ETA: time)
- [Step 2] (Owner: @name, ETA: time)

**Next Update:** [Time]
```

### Customer Communication - Initial

```markdown
Subject: [Service] - Service Disruption

We are currently investigating an issue affecting [service/feature].

**What's happening:**
[Brief, non-technical description]

**Impact:**
[What customers may experience]

**What we're doing:**
Our team is actively investigating and working to resolve this issue.

We will provide an update within [time] or sooner if we have new information.

We apologize for any inconvenience this may cause.
```

### Customer Communication - Update

```markdown
Subject: [Service] - Update on Service Disruption

**Current Status:** [Investigating/Identified/Implementing Fix]

**Update:**
[What has been learned/done since last update]

**Next Steps:**
[What is being done next]

**Expected Resolution:**
[If known, otherwise "We are working to resolve this as quickly as possible"]

Next update in [time] or when we have more information.
```

### Customer Communication - Resolved

```markdown
Subject: [Service] - Resolved

**Summary:**
The issue affecting [service/feature] has been resolved.

**What happened:**
[Brief, non-technical explanation]

**Duration:**
[Start time] to [End time] ([Duration])

**Impact:**
[What was affected]

**Resolution:**
[What was done to fix it]

**Prevention:**
[What will be done to prevent recurrence - if applicable]

We apologize for any inconvenience this may have caused. If you continue to experience issues, please contact support.
```

---

## Escalation Paths

### Technical Escalation

```
L1: On-Call Engineer
    |-- Can resolve: Common issues, documented procedures
    |-- Escalate when: Unfamiliar issue, needs code changes, > 30 min
    |
    v
L2: Team Lead / Senior Engineer
    |-- Can resolve: Complex issues, emergency changes
    |-- Escalate when: Multi-team issue, architectural decisions needed
    |
    v
L3: Engineering Manager / Architect
    |-- Can resolve: Cross-team coordination, major decisions
    |-- Escalate when: Business-critical, executive visibility needed
    |
    v
L4: VP Engineering / CTO
    |-- Can resolve: Resource allocation, vendor escalation
    |-- Escalate when: Company-wide impact, PR/legal involvement
```

### Business Escalation

| Situation | Escalate To |
|-----------|-------------|
| Customer data affected | Security Team + Legal |
| SLA breach | Account Manager + Customer Success |
| Revenue impact > $X | VP of Sales + Finance |
| PR risk | Communications / Marketing |
| Legal/compliance risk | Legal Team |

### Vendor Escalation

```bash
# AWS Support
# Premium Support: Create case in AWS Console with severity
aws support create-case \
  --subject "Production outage - EKS cluster" \
  --service-code "amazon-elastic-kubernetes-service" \
  --severity-code "critical" \
  --communication-body "Description of issue"

# For critical issues, also call AWS Support hotline
```

### Escalation Contact Matrix

| Team | Primary Contact | Secondary | Slack Channel |
|------|----------------|-----------|---------------|
| Platform | @platform-oncall | @platform-lead | #platform-support |
| Backend | @backend-oncall | @backend-lead | #backend-support |
| Frontend | @frontend-oncall | @frontend-lead | #frontend-support |
| Security | @security-oncall | @security-lead | #security-urgent |
| Database | @dba-oncall | @dba-lead | #database-support |

---

## Status Page Updates

### When to Update

| Severity | Initial Update | Update Frequency | Resolution |
|----------|---------------|------------------|------------|
| SEV1 | Within 10 min | Every 15-30 min | Immediately |
| SEV2 | Within 20 min | Every 30-60 min | Immediately |
| SEV3 | Within 1 hour | Every 2-4 hours | Within 1 hour |
| SEV4 | Optional | As needed | Optional |

### Status Levels

1. **Operational** - All systems working normally
2. **Degraded Performance** - System working but slower than normal
3. **Partial Outage** - Some functionality unavailable
4. **Major Outage** - Significant functionality unavailable
5. **Maintenance** - Planned downtime

### Status Update Commands

```bash
# Using statuspage CLI
statuspage incident create \
  --name "API latency issues" \
  --status investigating \
  --impact minor \
  --component-ids api-component-id

# Update incident
statuspage incident update <incident-id> \
  --status identified \
  --body "Root cause identified. Working on fix."

# Resolve incident
statuspage incident update <incident-id> \
  --status resolved \
  --body "Issue resolved. All systems operational."
```

### Status Page Best Practices

1. **Be honest** - Don't downplay issues
2. **Be clear** - Use simple, non-technical language
3. **Be timely** - Update before customers notice
4. **Be consistent** - Regular updates build trust
5. **Be complete** - Include all affected services

---

## Post-Incident Actions

### Immediate Actions (Within 1 hour of resolution)

```markdown
## Post-Incident Immediate Checklist

- [ ] Confirm all systems are stable
- [ ] Verify monitoring shows normal metrics
- [ ] Send resolution communication
- [ ] Update status page to resolved
- [ ] Document preliminary timeline
- [ ] Identify immediate follow-up items
- [ ] Assign owner for follow-up items
- [ ] Schedule post-mortem (SEV1/2: within 48 hours)
```

### Post-Mortem Requirements

| Severity | Post-Mortem Required | Timeline | Attendees |
|----------|---------------------|----------|-----------|
| SEV1 | Yes | 24-48 hours | All responders + management |
| SEV2 | Yes | 3-5 days | Responders + team leads |
| SEV3 | Optional | 1 week | Responders |
| SEV4 | No | - | - |

### Post-Mortem Process

1. **Create document** using [post-mortem template](post-mortem-template.md)
2. **Gather data** - Logs, metrics, timeline
3. **Interview responders** - Different perspectives
4. **Identify root cause** - 5 Whys analysis
5. **Define action items** - Preventive measures
6. **Schedule meeting** - Review with stakeholders
7. **Track action items** - Assign and follow up

### Learning and Improvement

```markdown
## Post-Incident Learning Checklist

- [ ] Update relevant runbooks with lessons learned
- [ ] Add new alerts if monitoring gaps found
- [ ] Update dashboards if visibility was lacking
- [ ] Create training materials if knowledge gap identified
- [ ] Share learnings in team meeting / company-wide
- [ ] Update incident response procedures if needed
```

### Metrics to Track

After each incident, record:

- **MTTA** (Mean Time to Acknowledge)
- **MTTD** (Mean Time to Detect)
- **MTTR** (Mean Time to Resolve)
- **Customer impact** (Users affected, duration)
- **Revenue impact** (If applicable)
- **Action items completed** (Follow-up tracking)

---

## Quick Reference

### Initial Response Commands

```bash
# Get cluster status quickly
kubectl get nodes && kubectl get pods -A | grep -v Running

# Check recent events
kubectl get events --sort-by='.lastTimestamp' -A | tail -50

# Check error logs across all pods
kubectl logs -l app=<app-name> --all-containers --tail=100 | grep -i error

# Quick health check
curl -s https://api.example.com/health | jq .

# Check metrics
kubectl top nodes && kubectl top pods -A --sort-by=cpu | head -20
```

### Useful Dashboards

- **Main Dashboard:** https://grafana.example.com/d/main
- **Error Rates:** https://grafana.example.com/d/errors
- **Latency:** https://grafana.example.com/d/latency
- **Infrastructure:** https://grafana.example.com/d/infra

### Important Links

- **Status Page:** https://status.example.com
- **PagerDuty:** https://example.pagerduty.com
- **Incident Channel:** #incidents
- **Runbooks:** This directory
- **On-Call Schedule:** https://example.pagerduty.com/schedules
