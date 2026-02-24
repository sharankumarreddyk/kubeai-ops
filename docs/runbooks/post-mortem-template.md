# Post-Mortem Template

Use this template for all SEV1 and SEV2 incidents. Copy this file and fill in the details.

---

# Post-Mortem: [Incident Title]

**Date:** YYYY-MM-DD
**Authors:** [Names of post-mortem authors]
**Status:** Draft | In Review | Final
**Incident Severity:** SEV1 | SEV2 | SEV3

---

## Incident Summary

[Provide a 2-3 sentence summary of the incident, including what happened, the impact, and the resolution.]

**Example:**
> On January 15, 2024, the API Gateway service experienced a complete outage lasting 45 minutes due to a misconfigured rate limit policy deployed during a routine update. Approximately 15,000 users were affected, resulting in failed API requests and degraded user experience. The issue was resolved by rolling back the configuration change.

---

## Timeline

All times in UTC.

| Time | Event |
|------|-------|
| HH:MM | **Detection:** [How was the incident detected? Alert name, customer report, etc.] |
| HH:MM | **Acknowledgment:** [Who acknowledged and when] |
| HH:MM | **Investigation Started:** [Initial investigation steps] |
| HH:MM | **Escalation:** [If applicable, who was escalated to] |
| HH:MM | **Root Cause Identified:** [When the root cause was identified] |
| HH:MM | **Mitigation Started:** [What mitigation was attempted] |
| HH:MM | **Mitigation Complete:** [When the fix was applied] |
| HH:MM | **Resolution Confirmed:** [When service was confirmed restored] |
| HH:MM | **All Clear:** [When incident was officially closed] |

### Detailed Timeline

**HH:MM - Detection**
[Detailed description of how the incident was detected]

**HH:MM - Initial Response**
[What actions were taken immediately]

**HH:MM - Investigation**
[Key investigation steps and findings]

**HH:MM - Mitigation**
[Mitigation actions taken and their effects]

**HH:MM - Resolution**
[Final resolution steps]

---

## Root Cause Analysis

### The Problem

[Describe the technical root cause in detail]

### 5 Whys Analysis

1. **Why did the outage occur?**
   - [Answer]

2. **Why did [Answer 1] happen?**
   - [Answer]

3. **Why did [Answer 2] happen?**
   - [Answer]

4. **Why did [Answer 3] happen?**
   - [Answer]

5. **Why did [Answer 4] happen?**
   - [Answer: This is typically the root cause]

### Contributing Factors

- **Factor 1:** [Description]
- **Factor 2:** [Description]
- **Factor 3:** [Description]

### Technical Details

[Include relevant technical details, code snippets, configuration changes, etc.]

```yaml
# Example: The problematic configuration
apiVersion: v1
kind: ConfigMap
metadata:
  name: rate-limit-config
data:
  # This value was incorrectly set to 1 instead of 1000
  requests-per-second: "1"
```

---

## Impact Assessment

### User Impact

| Metric | Value |
|--------|-------|
| **Duration** | X hours Y minutes |
| **Users Affected** | [Number or percentage] |
| **Requests Failed** | [Number] |
| **Error Rate Peak** | [Percentage] |

### Business Impact

| Metric | Value |
|--------|-------|
| **Revenue Loss** | $X (estimated) |
| **SLA Breach** | Yes/No |
| **SLA Credits Owed** | $X (if applicable) |

### Customer Communication

- **Status Page Updated:** Yes/No
- **Customer Notifications Sent:** Yes/No (Number: X)
- **Support Tickets Created:** [Number]
- **Social Media Mentions:** [Number]

### Affected Services

| Service | Impact Level | Duration |
|---------|--------------|----------|
| API Gateway | Full Outage | 45 min |
| User Dashboard | Degraded | 30 min |
| Mobile App | Degraded | 45 min |

---

## Response Evaluation

### What Went Well

1. **[Category]:** [Description]
   - Example: *Detection:* Automated alerting detected the issue within 2 minutes

2. **[Category]:** [Description]
   - Example: *Communication:* Status page was updated within 10 minutes

3. **[Category]:** [Description]
   - Example: *Resolution:* Rollback procedure worked as documented

### What Didn't Go Well

1. **[Category]:** [Description]
   - Example: *Testing:* Configuration change wasn't tested in staging

2. **[Category]:** [Description]
   - Example: *Monitoring:* Initial alerts were too noisy, causing alert fatigue

3. **[Category]:** [Description]
   - Example: *Documentation:* Runbook was outdated and caused confusion

### Where We Got Lucky

1. [Description of anything that could have made this worse but didn't]
   - Example: *The incident occurred during low-traffic hours*

---

## Action Items

### Immediate (Complete within 1 week)

| ID | Action Item | Owner | Due Date | Status |
|----|-------------|-------|----------|--------|
| 1 | [Action] | @name | YYYY-MM-DD | Not Started |
| 2 | [Action] | @name | YYYY-MM-DD | Not Started |

### Short-term (Complete within 1 month)

| ID | Action Item | Owner | Due Date | Status |
|----|-------------|-------|----------|--------|
| 3 | [Action] | @name | YYYY-MM-DD | Not Started |
| 4 | [Action] | @name | YYYY-MM-DD | Not Started |

### Long-term (Complete within 1 quarter)

| ID | Action Item | Owner | Due Date | Status |
|----|-------------|-------|----------|--------|
| 5 | [Action] | @name | YYYY-MM-DD | Not Started |
| 6 | [Action] | @name | YYYY-MM-DD | Not Started |

### Action Item Categories

When creating action items, consider these categories:

- **Prevention:** Stop this from happening again
- **Detection:** Catch this faster next time
- **Mitigation:** Reduce impact when it happens
- **Response:** Improve how we handle incidents
- **Documentation:** Update runbooks and procedures

---

## Lessons Learned

### Key Takeaways

1. **[Lesson 1]**
   - [Detailed explanation and how it applies broadly]

2. **[Lesson 2]**
   - [Detailed explanation and how it applies broadly]

3. **[Lesson 3]**
   - [Detailed explanation and how it applies broadly]

### Recommendations

1. **Process Changes:**
   - [Recommendation]

2. **Technical Changes:**
   - [Recommendation]

3. **Training/Knowledge:**
   - [Recommendation]

---

## Follow-up Schedule

| Date | Event | Attendees |
|------|-------|-----------|
| YYYY-MM-DD | Post-mortem review meeting | Incident responders, team leads |
| YYYY-MM-DD | Action item review (1 week) | Action item owners |
| YYYY-MM-DD | Action item review (1 month) | Action item owners |
| YYYY-MM-DD | Final review | Team leads |

---

## Appendix

### Related Incidents

- [Link to related incident 1]
- [Link to related incident 2]

### Supporting Data

#### Graphs and Charts

[Include relevant monitoring screenshots, graphs, or data visualizations]

#### Log Excerpts

```
[Relevant log entries]
```

#### Configuration Diffs

```diff
- old configuration
+ new configuration
```

### References

- [Link to incident channel]
- [Link to status page incident]
- [Link to relevant documentation]
- [Link to code changes/PRs]

---

## Post-Mortem Checklist

Before finalizing this post-mortem:

- [ ] Timeline is accurate and complete
- [ ] Root cause analysis is thorough (5 Whys completed)
- [ ] All impact metrics are documented
- [ ] Action items are specific and assigned
- [ ] Action items have due dates
- [ ] Lessons learned are documented
- [ ] Post-mortem reviewed by incident responders
- [ ] Post-mortem reviewed by team lead
- [ ] Action items tracked in project management system
- [ ] Follow-up meetings scheduled

---

## Document History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | YYYY-MM-DD | @name | Initial draft |
| 1.1 | YYYY-MM-DD | @name | Added timeline details |
| 2.0 | YYYY-MM-DD | @name | Final version after review |
