# Load Testing Suite

This directory contains load testing configurations using k6 for performance testing of the GitOps Platform services.

## Prerequisites

- [k6](https://k6.io/docs/getting-started/installation/) installed
- Services running and accessible
- Environment variables configured

## Test Types

### Basic Load Test (`k6/basic-load.js`)
Standard load test with 50 virtual users for 5 minutes.
- Tests GET /orders and POST /orders endpoints
- Includes ramp-up and ramp-down phases
- Thresholds: p95 < 500ms, error rate < 1%

```bash
k6 run k6/basic-load.js
```

### Stress Test (`k6/stress-test.js`)
Progressively increases load to find system breaking points.
- Starts at 10 VUs, increases to 500 VUs
- Monitors error rates and latency degradation
- Identifies maximum system capacity

```bash
k6 run k6/stress-test.js
```

### Soak Test (`k6/soak-test.js`)
Extended duration test for stability verification.
- Moderate load (30 VUs) for 1 hour
- Detects memory leaks and resource exhaustion
- Monitors long-term performance consistency

```bash
k6 run k6/soak-test.js
```

### Spike Test (`k6/spike-test.js`)
Simulates sudden traffic spikes.
- 10x normal traffic spike
- Tests autoscaling response
- Measures recovery time

```bash
k6 run k6/spike-test.js
```

## Scenarios

### Order Flow (`scenarios/order-flow.js`)
Complete order lifecycle simulation:
- Create order
- Update order status
- Cancel order
- Realistic user think times

### Notification Flow (`scenarios/notification-flow.js`)
Notification system testing:
- Send notifications via multiple channels
- Test delivery confirmation
- Measure latency

### Mixed Workload (`scenarios/mixed-workload.js`)
Realistic production traffic simulation:
- 60% read operations
- 30% write operations
- 10% complex operations

## Configuration

### Thresholds (`config/thresholds.json`)
Centralized threshold configuration for all tests.

## Environment Variables

```bash
export BASE_URL=http://localhost:8000
export API_KEY=your-api-key
export AUTH_TOKEN=your-auth-token
```

## Running with Custom Options

```bash
# Run with more VUs
k6 run --vus 100 --duration 10m k6/basic-load.js

# Run with environment variables
k6 run -e BASE_URL=http://api.example.com k6/basic-load.js

# Output results to JSON
k6 run --out json=results.json k6/basic-load.js

# Output to InfluxDB for Grafana dashboards
k6 run --out influxdb=http://localhost:8086/k6 k6/basic-load.js
```

## Interpreting Results

### Key Metrics
- **http_req_duration**: Response time distribution
- **http_req_failed**: Error rate
- **http_reqs**: Request throughput
- **vus**: Virtual user count over time

### Threshold Failures
If thresholds fail, the test will exit with a non-zero code.
Review the specific metric that failed and investigate:
- High latency: Check database queries, service bottlenecks
- High error rate: Check service logs, resource limits
- Memory issues: Check for leaks in soak test results

## CI/CD Integration

Add to your pipeline:

```yaml
load-test:
  stage: test
  image: grafana/k6
  script:
    - k6 run --out json=results.json k6/basic-load.js
  artifacts:
    paths:
      - results.json
```
