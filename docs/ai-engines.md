# AI Engine Configuration Guide

KubeAI-Ops supports multiple AI engines for root cause analysis. This guide covers configuration and best practices for each supported engine.

## Supported Engines

| Engine | Best For | Latency | Cost |
|--------|----------|---------|------|
| **Claude (Anthropic)** | Production, complex analysis | Medium | Per-token |
| **OpenAI** | Production, general purpose | Medium | Per-token |
| **Ollama** | Development, privacy-sensitive | Low | Free (self-hosted) |
| **AWS Bedrock** | AWS-native, enterprise | Medium | Per-token |
| **Mock** | Testing, demos | Instant | Free |

## Claude (Anthropic)

Claude excels at detailed technical analysis and provides high-quality root cause explanations.

### Configuration

```yaml
ai_engine:
  backend: "claude"
  claude:
    api_key: "${ANTHROPIC_API_KEY}"
    model: "claude-sonnet-4-20250514"  # or claude-3-opus, claude-3-haiku
    max_tokens: 2000
    temperature: 0.1
```

### Environment Variables

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
```

### Model Selection

| Model | Use Case | Speed | Quality |
|-------|----------|-------|---------|
| `claude-sonnet-4-20250514` | Balanced (recommended) | Fast | High |
| `claude-3-opus` | Complex analysis | Slower | Highest |
| `claude-3-haiku` | Simple issues, cost-sensitive | Fastest | Good |

## OpenAI

OpenAI's GPT models provide reliable analysis with broad language model capabilities.

### Configuration

```yaml
ai_engine:
  backend: "openai"
  openai:
    api_key: "${OPENAI_API_KEY}"
    model: "gpt-4-turbo"  # or gpt-4, gpt-3.5-turbo
    max_tokens: 2000
    temperature: 0.1
    organization: "${OPENAI_ORG_ID}"  # optional
```

### Environment Variables

```bash
export OPENAI_API_KEY="sk-..."
export OPENAI_ORG_ID="org-..."  # optional
```

### Model Selection

| Model | Use Case | Speed | Quality |
|-------|----------|-------|---------|
| `gpt-4-turbo` | Production (recommended) | Fast | Highest |
| `gpt-4` | Complex analysis | Medium | Highest |
| `gpt-3.5-turbo` | Cost-sensitive | Fastest | Good |

## Ollama (Local/Self-Hosted)

Ollama enables running open-source LLMs locally, ideal for development or privacy-sensitive environments.

### Prerequisites

```bash
# Install Ollama
curl -fsSL https://ollama.ai/install.sh | sh

# Pull a model
ollama pull llama3:8b
ollama pull mistral:7b
ollama pull codellama:13b
```

### Configuration

```yaml
ai_engine:
  backend: "ollama"
  ollama:
    base_url: "http://localhost:11434"
    model: "llama3:8b"
    timeout: 120
```

### Docker Compose

```yaml
services:
  ollama:
    image: ollama/ollama:latest
    ports:
      - "11434:11434"
    volumes:
      - ollama_data:/root/.ollama
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: 1
              capabilities: [gpu]

volumes:
  ollama_data:
```

### Model Selection

| Model | Parameters | VRAM | Quality |
|-------|------------|------|---------|
| `llama3:8b` | 8B | 8GB | Good (recommended) |
| `llama3:70b` | 70B | 48GB | Excellent |
| `mistral:7b` | 7B | 6GB | Good |
| `codellama:13b` | 13B | 12GB | Code-focused |

## AWS Bedrock

AWS Bedrock provides managed AI with enterprise security and compliance features.

### Prerequisites

```bash
# Configure AWS credentials
aws configure

# Enable model access in AWS Console
# Bedrock > Model access > Enable Claude, Titan, etc.
```

### Configuration

```yaml
ai_engine:
  backend: "bedrock"
  bedrock:
    model_id: "anthropic.claude-3-sonnet-20240229-v1:0"
    region: "us-east-1"
    max_tokens: 2000
    temperature: 0.1
```

### IAM Policy

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "bedrock:InvokeModel",
        "bedrock:InvokeModelWithResponseStream"
      ],
      "Resource": [
        "arn:aws:bedrock:*::foundation-model/anthropic.claude-*",
        "arn:aws:bedrock:*::foundation-model/amazon.titan-*"
      ]
    }
  ]
}
```

### Available Models

| Model ID | Provider | Notes |
|----------|----------|-------|
| `anthropic.claude-3-sonnet-20240229-v1:0` | Anthropic | Recommended |
| `anthropic.claude-3-haiku-20240307-v1:0` | Anthropic | Fast, cost-effective |
| `amazon.titan-text-express-v1` | Amazon | AWS-native |
| `meta.llama3-8b-instruct-v1:0` | Meta | Open-source |

## Mock Engine

The mock engine simulates AI responses for testing without API costs.

### Configuration

```yaml
ai_engine:
  backend: "mock"
  mock:
    response_delay_ms: 500
    confidence_range: [0.7, 0.95]
    scenarios:
      - trigger: "OOMKilled"
        root_cause: "Memory leak detected in application"
        recommended_action: "restart_pod"
        confidence: 0.92

      - trigger: "CrashLoopBackOff"
        root_cause: "Application failing health checks"
        recommended_action: "check_logs"
        confidence: 0.85

      - trigger: "HighCPU"
        root_cause: "CPU-intensive operation or infinite loop"
        recommended_action: "scale_deployment"
        confidence: 0.78
```

### Custom Scenarios

Add custom scenarios matching your test cases:

```yaml
mock:
  scenarios:
    - trigger: "DatabaseConnectionTimeout"
      root_cause: "Database connection pool exhausted"
      recommended_action: "restart_pod"
      confidence: 0.88
      details:
        affected_service: "order-service"
        database: "postgresql"
        connection_count: 100
```

## Engine Selection Strategy

### Development

```yaml
# Use Ollama for local development
ai_engine:
  backend: "ollama"
```

### Testing/CI

```yaml
# Use mock for automated tests
ai_engine:
  backend: "mock"
```

### Staging

```yaml
# Use same as production with lower tier model
ai_engine:
  backend: "claude"
  claude:
    model: "claude-3-haiku"
```

### Production

```yaml
# Use Claude or OpenAI for production
ai_engine:
  backend: "claude"
  claude:
    model: "claude-sonnet-4-20250514"
```

## Fallback Configuration

Configure automatic fallback between engines:

```yaml
ai_engine:
  backend: "claude"
  fallback:
    enabled: true
    order:
      - "claude"
      - "openai"
      - "ollama"
    on_error: true
    on_timeout: true
    timeout_ms: 30000
```

## Performance Tuning

### Token Limits

```yaml
ai_engine:
  claude:
    max_tokens: 2000      # Response length
    max_context: 8000     # Input context limit
```

### Temperature

| Temperature | Use Case |
|-------------|----------|
| 0.0 - 0.2 | Deterministic, consistent responses |
| 0.3 - 0.5 | Balanced creativity |
| 0.6 - 1.0 | More creative, varied responses |

**Recommended:** 0.1 for incident analysis (deterministic)

### Caching

```yaml
ai_engine:
  cache:
    enabled: true
    ttl_seconds: 300
    max_size: 1000
```

## Monitoring

### Metrics Exposed

| Metric | Description |
|--------|-------------|
| `ai_engine_requests_total` | Total requests by engine |
| `ai_engine_latency_seconds` | Response latency histogram |
| `ai_engine_errors_total` | Error count by type |
| `ai_engine_tokens_used_total` | Token usage (for cost tracking) |

### Grafana Dashboard

A pre-configured dashboard is available at:
```
observability/grafana/dashboards/ai-engine-metrics.json
```

## Cost Optimization

### Per-Token Pricing (Approximate)

| Engine | Input (per 1K) | Output (per 1K) |
|--------|----------------|-----------------|
| Claude Sonnet | $0.003 | $0.015 |
| Claude Haiku | $0.00025 | $0.00125 |
| GPT-4 Turbo | $0.01 | $0.03 |
| GPT-3.5 Turbo | $0.0005 | $0.0015 |
| Ollama | Free | Free |

### Cost Reduction Strategies

1. **Use appropriate model tier** - Haiku/GPT-3.5 for simple issues
2. **Enable caching** - Avoid re-analyzing similar incidents
3. **Set token limits** - Cap response length
4. **Use mock for testing** - Zero cost for CI/CD
5. **Batch similar alerts** - Correlate before analysis

## Troubleshooting

### Common Issues

**API Key Invalid**
```
Error: Invalid API key
```
- Verify key is set correctly
- Check key permissions
- Ensure key hasn't expired

**Rate Limited**
```
Error: Rate limit exceeded
```
- Implement exponential backoff
- Consider upgrading API tier
- Use caching to reduce requests

**Model Not Available**
```
Error: Model not found
```
- Check model ID spelling
- Verify model access (Bedrock)
- Ensure Ollama model is pulled

**Timeout**
```
Error: Request timed out
```
- Increase timeout setting
- Check network connectivity
- Consider using faster model
