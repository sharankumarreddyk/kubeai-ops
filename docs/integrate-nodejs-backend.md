# Integrating Your Node.js Backend with the GitOps AI Platform

This guide shows how to connect your existing Node.js backend to the AI-powered incident response platform.

## Overview

```
┌─────────────────────┐
│  Your Node.js App   │
│  (your-backend)     │
└──────────┬──────────┘
           │
           ▼
┌─────────────────────────────────────────────────────────┐
│                 WHAT YOU NEED TO ADD                    │
│                                                         │
│  1. Prometheus metrics ──► /metrics endpoint            │
│  2. Structured JSON logs ──► console.log as JSON        │
│  3. Health endpoints ──► /health, /ready                │
└──────────┬──────────────────────────────────────────────┘
           │
           ▼
┌─────────────────────────────────────────────────────────┐
│              PLATFORM MONITORS YOUR APP                 │
│                                                         │
│  Prometheus ◄── scrapes /metrics every 15s             │
│  Loki ◄─────── collects JSON logs                       │
│  AI Agent ◄─── receives alerts, analyzes, fixes         │
└─────────────────────────────────────────────────────────┘
```

---

## Step 1: Add Prometheus Metrics to Your Node.js App

Install the package:
```bash
npm install prom-client
```

Add to your app:
```javascript
// metrics.js
const promClient = require('prom-client');

// Collect default metrics (CPU, memory, event loop)
promClient.collectDefaultMetrics({ prefix: 'nodejs_' });

// Custom metrics for your app
const httpRequestsTotal = new promClient.Counter({
  name: 'http_requests_total',
  help: 'Total number of HTTP requests',
  labelNames: ['method', 'path', 'status']
});

const httpRequestDuration = new promClient.Histogram({
  name: 'http_request_duration_seconds',
  help: 'Duration of HTTP requests in seconds',
  labelNames: ['method', 'path'],
  buckets: [0.01, 0.05, 0.1, 0.5, 1, 2, 5, 10]
});

// Middleware to track requests
function metricsMiddleware(req, res, next) {
  const start = Date.now();

  res.on('finish', () => {
    const duration = (Date.now() - start) / 1000;
    httpRequestsTotal.inc({ method: req.method, path: req.route?.path || req.path, status: res.statusCode });
    httpRequestDuration.observe({ method: req.method, path: req.route?.path || req.path }, duration);
  });

  next();
}

// Metrics endpoint
async function metricsHandler(req, res) {
  res.set('Content-Type', promClient.register.contentType);
  res.send(await promClient.register.metrics());
}

module.exports = { metricsMiddleware, metricsHandler, httpRequestsTotal, httpRequestDuration };
```

Use in your Express app:
```javascript
const express = require('express');
const { metricsMiddleware, metricsHandler } = require('./metrics');

const app = express();

// Add metrics middleware
app.use(metricsMiddleware);

// Expose metrics endpoint (Prometheus will scrape this)
app.get('/metrics', metricsHandler);

// Your existing routes
app.get('/api/users', (req, res) => { /* ... */ });
app.post('/api/orders', (req, res) => { /* ... */ });
```

---

## Step 2: Add Structured JSON Logging

Install winston:
```bash
npm install winston
```

Create logger:
```javascript
// logger.js
const winston = require('winston');

const logger = winston.createLogger({
  level: process.env.LOG_LEVEL || 'info',
  format: winston.format.combine(
    winston.format.timestamp(),
    winston.format.errors({ stack: true }),
    winston.format.json()  // IMPORTANT: JSON format for Loki
  ),
  defaultMeta: {
    service: 'your-node-backend',
    version: process.env.APP_VERSION || '1.0.0'
  },
  transports: [
    new winston.transports.Console()
  ]
});

module.exports = logger;
```

Use in your app:
```javascript
const logger = require('./logger');

// Info logs
logger.info('Server started', { port: 3000 });
logger.info('Order created', { orderId: '123', userId: 'user-456', amount: 99.99 });

// Error logs (these trigger AI analysis)
logger.error('Database connection failed', {
  error: err.message,
  stack: err.stack,
  host: 'db.example.com'
});

// Warning logs
logger.warn('High memory usage', {
  memoryUsed: process.memoryUsage().heapUsed,
  threshold: 500000000
});
```

---

## Step 3: Add Health Endpoints

```javascript
// health.js
let isReady = false;

// Call this after your app is fully initialized
function setReady() {
  isReady = true;
}

function healthHandler(req, res) {
  // Basic health check - is the process running?
  res.json({ status: 'healthy', timestamp: new Date().toISOString() });
}

function readyHandler(req, res) {
  // Readiness check - is the app ready to receive traffic?
  if (isReady) {
    res.json({ status: 'ready', timestamp: new Date().toISOString() });
  } else {
    res.status(503).json({ status: 'not ready' });
  }
}

module.exports = { healthHandler, readyHandler, setReady };
```

Add to Express:
```javascript
const { healthHandler, readyHandler, setReady } = require('./health');

app.get('/health', healthHandler);  // For liveness probe
app.get('/ready', readyHandler);    // For readiness probe

// After DB connection, cache connection, etc.
connectToDatabase().then(() => {
  setReady();
  app.listen(3000);
});
```

---

## Step 4: Create Kubernetes Deployment

Create `kubernetes/deployment.yaml`:
```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: your-node-backend
  namespace: gitops-platform
  labels:
    app: your-node-backend
spec:
  replicas: 2
  selector:
    matchLabels:
      app: your-node-backend
  template:
    metadata:
      labels:
        app: your-node-backend
      annotations:
        # IMPORTANT: These annotations enable Prometheus scraping
        prometheus.io/scrape: "true"
        prometheus.io/port: "3000"
        prometheus.io/path: "/metrics"
    spec:
      containers:
        - name: your-node-backend
          image: your-registry/your-node-backend:v1.0.0
          ports:
            - containerPort: 3000
              name: http
          env:
            - name: NODE_ENV
              value: "production"
            - name: LOG_LEVEL
              value: "info"
            - name: DATABASE_URL
              valueFrom:
                secretKeyRef:
                  name: your-node-secrets
                  key: DATABASE_URL
          # Health checks - Kubernetes will restart unhealthy pods
          livenessProbe:
            httpGet:
              path: /health
              port: 3000
            initialDelaySeconds: 10
            periodSeconds: 10
          readinessProbe:
            httpGet:
              path: /ready
              port: 3000
            initialDelaySeconds: 5
            periodSeconds: 5
          resources:
            requests:
              cpu: 100m
              memory: 256Mi
            limits:
              cpu: 500m
              memory: 512Mi
---
apiVersion: v1
kind: Service
metadata:
  name: your-node-backend
  namespace: gitops-platform
spec:
  selector:
    app: your-node-backend
  ports:
    - port: 3000
      targetPort: 3000
      name: http
```

---

## Step 5: Create Dockerfile

```dockerfile
FROM node:20-alpine

WORKDIR /app

# Install dependencies
COPY package*.json ./
RUN npm ci --only=production

# Copy source
COPY src/ ./src/

# Non-root user for security
RUN addgroup -g 1001 -S nodejs && \
    adduser -S nodejs -u 1001
USER nodejs

# Health check
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s \
  CMD wget --no-verbose --tries=1 --spider http://localhost:3000/health || exit 1

EXPOSE 3000

CMD ["node", "src/app.js"]
```

---

## Step 6: Add Alert Rules for Your Service

Create `observability/prometheus/alerting-rules/your-node-backend-alerts.yaml`:
```yaml
apiVersion: monitoring.coreos.com/v1
kind: PrometheusRule
metadata:
  name: your-node-backend-alerts
  namespace: monitoring
spec:
  groups:
    - name: your-node-backend
      rules:
        # High Error Rate
        - alert: YourNodeBackendHighErrorRate
          expr: |
            sum(rate(http_requests_total{app="your-node-backend", status=~"5.."}[5m]))
            / sum(rate(http_requests_total{app="your-node-backend"}[5m])) > 0.05
          for: 5m
          labels:
            severity: critical
            service: your-node-backend
          annotations:
            summary: "High error rate on your-node-backend (> 5%)"
            runbook_url: "https://wiki.example.com/runbooks/high-error-rate"

        # High Latency
        - alert: YourNodeBackendHighLatency
          expr: |
            histogram_quantile(0.99,
              sum(rate(http_request_duration_seconds_bucket{app="your-node-backend"}[5m])) by (le)
            ) > 2
          for: 5m
          labels:
            severity: warning
            service: your-node-backend
          annotations:
            summary: "High latency on your-node-backend (p99 > 2s)"

        # High Memory Usage
        - alert: YourNodeBackendHighMemory
          expr: |
            nodejs_heap_size_used_bytes{app="your-node-backend"}
            / nodejs_heap_size_total_bytes{app="your-node-backend"} > 0.9
          for: 10m
          labels:
            severity: warning
            service: your-node-backend
          annotations:
            summary: "High memory usage on your-node-backend (> 90%)"

        # Pod Restarts
        - alert: YourNodeBackendPodRestarts
          expr: |
            increase(kube_pod_container_status_restarts_total{container="your-node-backend"}[1h]) > 3
          for: 5m
          labels:
            severity: critical
            service: your-node-backend
          annotations:
            summary: "your-node-backend is crash-looping"
```

---

## Step 7: Update AI Agent to Monitor Your Service

Add your service to `ai-incident-agent/config/agent-config.yaml`:
```yaml
kubernetes:
  namespaces_to_monitor:
    - "gitops-platform"  # Your service's namespace

prometheus:
  queries:
    # Add queries specific to your Node.js service
    node_memory: 'nodejs_heap_size_used_bytes{app="your-node-backend"}'
    node_cpu: 'rate(process_cpu_seconds_total{app="your-node-backend"}[5m])'
    node_requests: 'rate(http_requests_total{app="your-node-backend"}[5m])'
    node_errors: 'rate(http_requests_total{app="your-node-backend", status=~"5.."}[5m])'

loki:
  queries:
    node_errors: '{app="your-node-backend"} |= "error" | json'
    node_exceptions: '{app="your-node-backend"} |~ "(?i)(exception|error|fatal)" | json'
```

---

## How It All Works Together

```
1. YOUR NODE.JS APP RUNS
   └─► Exposes /metrics endpoint
   └─► Outputs JSON logs to stdout

2. PROMETHEUS SCRAPES METRICS (every 15s)
   └─► Stores: http_requests_total, http_request_duration_seconds, nodejs_heap_size_used_bytes

3. PROMTAIL COLLECTS LOGS
   └─► Sends to Loki with labels: {app="your-node-backend", namespace="gitops-platform"}

4. SOMETHING GOES WRONG
   └─► Memory spikes to 95%
   └─► Error rate jumps to 10%

5. ALERTMANAGER FIRES ALERT
   └─► Alert: "YourNodeBackendHighMemory"
   └─► Sends webhook to AI Agent

6. AI AGENT RECEIVES ALERT
   └─► Queries Prometheus: "What's the memory trend?"
   └─► Queries Loki: "Any error logs in the last 15 minutes?"
   └─► Finds: "heap out of memory" errors in logs

7. AI AGENT ASKS CLAUDE
   └─► "Service your-node-backend has 95% memory usage.
        Logs show 'heap out of memory' errors.
        Pod restarted 3 times. What's the root cause?"

8. CLAUDE RESPONDS
   └─► "Memory leak detected, likely from unclosed connections
        or large objects not being garbage collected.
        Recommended: Restart pod, then investigate with heap dump."

9. AI AGENT TAKES ACTION
   └─► Executes: kubectl delete pod your-node-backend-xyz
   └─► Records incident with root cause analysis

10. YOU GET NOTIFIED ON SLACK
    └─► "✅ Incident INC-042 auto-resolved
         Service: your-node-backend
         Issue: Memory leak causing OOM
         Action: Pod restarted
         Status: Healthy"
```

---

## Quick Start Checklist

- [ ] Add `prom-client` to your Node.js app
- [ ] Expose `/metrics` endpoint
- [ ] Use `winston` with JSON format for logging
- [ ] Add `/health` and `/ready` endpoints
- [ ] Add Prometheus annotations to your Kubernetes deployment
- [ ] Create alert rules for your service
- [ ] Deploy to Kubernetes
- [ ] Verify metrics appear in Grafana
- [ ] Verify logs appear in Loki
- [ ] Test by triggering an error and watching the AI agent respond

---

## Minimal Code Changes Required

If you already have a Node.js Express app, you only need to add ~50 lines of code:

```javascript
// Add these to your existing app.js

// 1. Metrics (20 lines)
const promClient = require('prom-client');
promClient.collectDefaultMetrics();
app.get('/metrics', async (req, res) => {
  res.set('Content-Type', promClient.register.contentType);
  res.send(await promClient.register.metrics());
});

// 2. JSON Logging (10 lines)
const winston = require('winston');
const logger = winston.createLogger({
  format: winston.format.json(),
  transports: [new winston.transports.Console()]
});
// Replace console.log with logger.info, console.error with logger.error

// 3. Health endpoints (10 lines)
app.get('/health', (req, res) => res.json({ status: 'ok' }));
app.get('/ready', (req, res) => res.json({ status: 'ready' }));
```

That's it! The platform handles everything else automatically.
