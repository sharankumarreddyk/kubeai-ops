# ADR-004: Observability Stack Selection

## Status

Accepted

## Date

2024-02-10

## Context

The GitOps Platform requires comprehensive observability to monitor application health, debug issues, and provide insights into system behavior. Observability encompasses three pillars: metrics, logs, and traces.

### Background

- Running 10+ microservices with plans to scale to 50+
- Need to monitor both application and infrastructure metrics
- Distributed tracing required for debugging microservice interactions
- Log aggregation needed for centralized troubleshooting
- Cost is a significant factor with growing data volumes
- Team prefers open standards to avoid vendor lock-in
- Integration with Kubernetes-native tooling is important

### Requirements

- Metrics collection and visualization
- Log aggregation and search
- Distributed tracing
- Alerting capabilities
- Kubernetes-native integration
- Scalable to handle growing data volumes
- Cost-effective (prefer open source)
- Active community and long-term viability

## Decision

We will use the following open-source observability stack:

| Pillar | Tool | Purpose |
|--------|------|---------|
| Metrics | **Prometheus** | Time-series metrics collection and storage |
| Visualization | **Grafana** | Dashboards and visualization |
| Logs | **Loki** | Log aggregation and querying |
| Traces | **Tempo** | Distributed tracing backend |
| Collection | **OpenTelemetry** | Instrumentation and data collection |

### Implementation Details

**Prometheus**:
- Deploy via kube-prometheus-stack Helm chart
- Use ServiceMonitor CRDs for service discovery
- Configure alerting rules for critical metrics
- Retention: 15 days local, long-term in object storage

**Grafana**:
- Central visualization for all data sources
- Pre-built dashboards for Kubernetes, ArgoCD, and applications
- RBAC integration with corporate SSO
- Alerting to Slack and PagerDuty

**Loki**:
- Log aggregation without full-text indexing
- Label-based querying (matches Prometheus model)
- Store logs in S3 for cost efficiency
- Retention: 30 days

**Tempo**:
- Distributed tracing with minimal infrastructure
- S3 backend for trace storage
- Integration with Grafana for trace visualization
- Trace-to-logs and trace-to-metrics correlation

**OpenTelemetry**:
- Language-specific SDKs for application instrumentation
- OTEL Collector for data pipeline
- Export to Prometheus, Loki, and Tempo

## Consequences

### Positive

- **Cost-effective**: Open-source tools with no licensing costs
- **Unified experience**: Grafana provides single pane of glass for all observability data
- **Kubernetes-native**: Excellent integration with Kubernetes ecosystem
- **Label consistency**: Prometheus, Loki, and Tempo use consistent labeling model
- **Active community**: Large communities and extensive documentation
- **No vendor lock-in**: OpenTelemetry standard ensures portability
- **Scalability**: Each component can scale independently
- **Correlation**: Native support for metrics-logs-traces correlation in Grafana

### Negative

- **Operational overhead**: Multiple components to deploy, configure, and maintain
- **Learning curve**: Team needs to learn multiple tools
- **Resource requirements**: Full stack requires significant cluster resources
- **Query language differences**: PromQL vs LogQL vs TraceQL (though similar)
- **High availability complexity**: Each component has its own HA story
- **Storage management**: Need to manage retention and storage backends

### Neutral

- Need to define and maintain Grafana dashboards
- Requires instrumentation effort for applications
- Alert rules need ongoing tuning

## Alternatives Considered

### Alternative 1: Datadog

**Description**: Fully managed observability platform with metrics, logs, traces, and more.

**Pros**:
- Single platform for all observability needs
- Minimal operational overhead
- Excellent user experience
- AI-powered insights
- Extensive integrations
- Professional support

**Cons**:
- Significant cost at scale ($15-27 per host/month + data volume)
- Vendor lock-in
- Data leaves your infrastructure
- Unpredictable costs with traffic spikes
- Limited customization

**Why not chosen**: Cost was the primary factor. At our projected scale, Datadog would cost $50,000-100,000+ annually. The open-source stack provides comparable functionality at a fraction of the cost.

### Alternative 2: New Relic

**Description**: Full-stack observability platform with generous free tier.

**Pros**:
- 100GB free ingestion per month
- All-in-one platform
- Good Kubernetes integration
- APM capabilities
- Error tracking

**Cons**:
- Expensive at scale beyond free tier
- Proprietary query language (NRQL)
- Data retention limitations
- Vendor lock-in

**Why not chosen**: While the free tier is attractive, our data volumes would quickly exceed it. The proprietary nature and eventual costs led us to prefer open source.

### Alternative 3: ELK Stack (Elasticsearch, Logstash, Kibana)

**Description**: Traditional open-source log aggregation with metrics capabilities.

**Pros**:
- Powerful full-text search
- Mature ecosystem
- Kibana visualization
- Elastic APM for tracing

**Cons**:
- Resource intensive (Elasticsearch needs significant memory)
- Complex to operate at scale
- Full-text indexing expensive for high-volume logs
- Licensing changes (Elastic License 2.0)

**Why not chosen**: Elasticsearch's resource requirements and operational complexity were concerns. Loki's approach of indexing only labels is more cost-effective for our log volumes. The licensing changes also introduced uncertainty.

### Alternative 4: AWS Native (CloudWatch, X-Ray)

**Description**: Use AWS-native observability services.

**Pros**:
- Deep AWS integration
- No infrastructure to manage
- Pay-per-use pricing
- Works well with other AWS services

**Cons**:
- Vendor lock-in to AWS
- CloudWatch dashboards less powerful than Grafana
- Higher costs at scale
- Limited customization
- Harder to use with local development

**Why not chosen**: While convenient, AWS-native tools would increase vendor lock-in and costs. We prefer portable open-source tools that work consistently across environments.

## References

- [Prometheus Documentation](https://prometheus.io/docs/)
- [Grafana Documentation](https://grafana.com/docs/)
- [Loki Documentation](https://grafana.com/docs/loki/)
- [Tempo Documentation](https://grafana.com/docs/tempo/)
- [OpenTelemetry Documentation](https://opentelemetry.io/docs/)
- [kube-prometheus-stack](https://github.com/prometheus-community/helm-charts/tree/main/charts/kube-prometheus-stack)
- [Three Pillars of Observability](https://www.oreilly.com/library/view/distributed-systems-observability/9781492033431/)
