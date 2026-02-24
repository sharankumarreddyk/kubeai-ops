# AWS Bedrock Setup Guide

This guide covers how to configure the AI Incident Agent to use AWS Bedrock as the AI engine.

## Overview

AWS Bedrock provides access to foundation models from various providers including:
- **Anthropic Claude** (Claude 3 Opus, Sonnet, Haiku, and Claude v2)
- **Amazon Titan** (Text Express, Text Lite)
- **Meta Llama** (Llama 3 70B, Llama 3 8B)

## Prerequisites

1. An AWS account with Bedrock access
2. Model access requested and approved in the AWS Console
3. Appropriate IAM permissions

## IAM Policy Required

Create an IAM policy with the following permissions:

```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Sid": "BedrockInvokeModel",
            "Effect": "Allow",
            "Action": [
                "bedrock:InvokeModel",
                "bedrock:InvokeModelWithResponseStream"
            ],
            "Resource": [
                "arn:aws:bedrock:*::foundation-model/anthropic.claude-3-opus-20240229-v1:0",
                "arn:aws:bedrock:*::foundation-model/anthropic.claude-3-sonnet-20240229-v1:0",
                "arn:aws:bedrock:*::foundation-model/anthropic.claude-3-haiku-20240307-v1:0",
                "arn:aws:bedrock:*::foundation-model/anthropic.claude-v2:1",
                "arn:aws:bedrock:*::foundation-model/amazon.titan-text-express-v1",
                "arn:aws:bedrock:*::foundation-model/amazon.titan-text-lite-v1",
                "arn:aws:bedrock:*::foundation-model/meta.llama3-70b-instruct-v1:0",
                "arn:aws:bedrock:*::foundation-model/meta.llama3-8b-instruct-v1:0"
            ]
        }
    ]
}
```

For a more restrictive policy, limit to specific models and regions:

```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Sid": "BedrockInvokeModel",
            "Effect": "Allow",
            "Action": "bedrock:InvokeModel",
            "Resource": "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-3-sonnet-20240229-v1:0"
        }
    ]
}
```

## Model Access Request Process

Before using Bedrock models, you must request access in the AWS Console:

1. Navigate to the [AWS Bedrock Console](https://console.aws.amazon.com/bedrock/)
2. Select your region (e.g., us-east-1)
3. Go to **Model access** in the left navigation
4. Click **Manage model access**
5. Select the models you want to use:
   - Anthropic: Claude 3 Opus, Sonnet, Haiku
   - Amazon: Titan Text Express, Titan Text Lite
   - Meta: Llama 3 70B, Llama 3 8B
6. Click **Request model access**
7. Accept the End User License Agreement (EULA) for each provider
8. Wait for approval (usually immediate for most models)

## Configuration Options

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `INCIDENT_AGENT_AI_ENGINE` | Set to `bedrock` | `mock` |
| `INCIDENT_AGENT_BEDROCK_REGION` | AWS region | `us-east-1` |
| `INCIDENT_AGENT_BEDROCK_MODEL_ID` | Bedrock model ID | `anthropic.claude-3-sonnet-20240229-v1:0` |
| `INCIDENT_AGENT_BEDROCK_PROFILE_NAME` | AWS profile name (optional) | - |
| `INCIDENT_AGENT_BEDROCK_ROLE_ARN` | IAM role to assume (optional) | - |
| `INCIDENT_AGENT_AWS_ACCESS_KEY_ID` | Static access key (not recommended) | - |
| `INCIDENT_AGENT_AWS_SECRET_ACCESS_KEY` | Static secret key (not recommended) | - |

### Supported Models

| Model ID | Provider | Max Tokens | Notes |
|----------|----------|------------|-------|
| `anthropic.claude-3-opus-20240229-v1:0` | Anthropic | 4096 | Most capable |
| `anthropic.claude-3-sonnet-20240229-v1:0` | Anthropic | 4096 | Balanced (recommended) |
| `anthropic.claude-3-haiku-20240307-v1:0` | Anthropic | 4096 | Fastest |
| `anthropic.claude-v2:1` | Anthropic | 4096 | Legacy |
| `amazon.titan-text-express-v1` | Amazon | 8192 | Fast |
| `amazon.titan-text-lite-v1` | Amazon | 4096 | Lightweight |
| `meta.llama3-70b-instruct-v1:0` | Meta | 2048 | Open source |
| `meta.llama3-8b-instruct-v1:0` | Meta | 2048 | Lightweight |

## Authentication Methods

### 1. IAM Roles (Recommended for EKS)

Using IAM Roles for Service Accounts (IRSA) is the recommended approach for EKS deployments.

#### Create an IAM Role for the Service Account

```bash
# Create the IAM role
eksctl create iamserviceaccount \
  --name ai-incident-agent \
  --namespace incident-agent \
  --cluster your-cluster-name \
  --attach-policy-arn arn:aws:iam::YOUR_ACCOUNT:policy/BedrockInvokePolicy \
  --approve
```

#### Configure the Kubernetes Deployment

```yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: ai-incident-agent
  namespace: incident-agent
  annotations:
    eks.amazonaws.com/role-arn: arn:aws:iam::YOUR_ACCOUNT:role/ai-incident-agent-role
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: ai-incident-agent
spec:
  template:
    spec:
      serviceAccountName: ai-incident-agent
      containers:
      - name: agent
        env:
        - name: INCIDENT_AGENT_AI_ENGINE
          value: "bedrock"
        - name: INCIDENT_AGENT_BEDROCK_REGION
          value: "us-east-1"
        - name: INCIDENT_AGENT_BEDROCK_MODEL_ID
          value: "anthropic.claude-3-sonnet-20240229-v1:0"
```

### 2. AWS Profiles

For local development or non-EKS environments:

```bash
# Configure AWS profile
aws configure --profile bedrock-profile

# Set environment variable
export INCIDENT_AGENT_AI_ENGINE=bedrock
export INCIDENT_AGENT_BEDROCK_PROFILE_NAME=bedrock-profile
export INCIDENT_AGENT_BEDROCK_REGION=us-east-1
```

### 3. Assumed Roles

For cross-account access or temporary credentials:

```bash
export INCIDENT_AGENT_AI_ENGINE=bedrock
export INCIDENT_AGENT_BEDROCK_ROLE_ARN=arn:aws:iam::TARGET_ACCOUNT:role/bedrock-access-role
export INCIDENT_AGENT_BEDROCK_REGION=us-east-1
```

Trust policy for the role:

```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Principal": {
                "AWS": "arn:aws:iam::SOURCE_ACCOUNT:root"
            },
            "Action": "sts:AssumeRole",
            "Condition": {
                "StringEquals": {
                    "sts:ExternalId": "ai-incident-agent"
                }
            }
        }
    ]
}
```

### 4. Static Credentials (Not Recommended)

Only use for development or testing:

```bash
export INCIDENT_AGENT_AI_ENGINE=bedrock
export INCIDENT_AGENT_AWS_ACCESS_KEY_ID=AKIA...
export INCIDENT_AGENT_AWS_SECRET_ACCESS_KEY=...
export INCIDENT_AGENT_BEDROCK_REGION=us-east-1
```

## Example Usage

### Basic Configuration

```python
from agent.config import get_settings, create_ai_engine, AIEngine

# Via environment variables
import os
os.environ["INCIDENT_AGENT_AI_ENGINE"] = "bedrock"
os.environ["INCIDENT_AGENT_BEDROCK_REGION"] = "us-east-1"
os.environ["INCIDENT_AGENT_BEDROCK_MODEL_ID"] = "anthropic.claude-3-sonnet-20240229-v1:0"

# Create the engine
settings = get_settings()
engine = create_ai_engine(settings)

# Initialize and use
await engine.initialize()
analysis = await engine.analyze_incident(incident, logs, metrics)
```

### Direct Configuration

```python
from agent.ai_engine import BedrockEngine
from agent.ai_engine.bedrock_engine import BedrockConfig

config = BedrockConfig(
    region="us-east-1",
    model_id="anthropic.claude-3-sonnet-20240229-v1:0",
    max_tokens=4096,
    temperature=0.1,
    profile_name="bedrock-profile",  # Optional
)

engine = BedrockEngine(config=config)
await engine.initialize()

# Check health
is_healthy = await engine.health_check()

# Analyze incident
analysis = await engine.analyze_incident(
    incident={"id": "inc-123", "title": "High CPU Usage", ...},
    logs=[{"timestamp": "...", "message": "...", ...}],
    metrics={"cpu": {"current": 95, ...}}
)

# Get remediation suggestion
remediation = await engine.suggest_remediation(analysis)

# Generate human-readable explanation
explanation = await engine.explain_root_cause(incident)

# Cleanup
await engine.close()
```

## Docker Compose Example

```yaml
services:
  ai-incident-agent:
    image: ai-incident-agent:latest
    environment:
      INCIDENT_AGENT_AI_ENGINE: bedrock
      INCIDENT_AGENT_BEDROCK_REGION: us-east-1
      INCIDENT_AGENT_BEDROCK_MODEL_ID: anthropic.claude-3-sonnet-20240229-v1:0
      # For local development with AWS profile
      AWS_PROFILE: bedrock-profile
    volumes:
      # Mount AWS credentials for local development
      - ~/.aws:/root/.aws:ro
```

## Kubernetes ConfigMap Example

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: ai-incident-agent-config
  namespace: incident-agent
data:
  INCIDENT_AGENT_AI_ENGINE: "bedrock"
  INCIDENT_AGENT_BEDROCK_REGION: "us-east-1"
  INCIDENT_AGENT_BEDROCK_MODEL_ID: "anthropic.claude-3-sonnet-20240229-v1:0"
  INCIDENT_AGENT_ANONYMIZATION_ENABLED: "true"
```

## Error Handling

The Bedrock engine handles common errors:

| Error | Cause | Solution |
|-------|-------|----------|
| `AccessDeniedException` | No model access | Request model access in AWS Console |
| `ThrottlingException` | Rate limiting | Automatic retry with exponential backoff |
| `ValidationException` | Invalid request | Check model ID and request format |
| `ResourceNotFoundException` | Model not found | Verify model ID and region |
| `NoCredentialsError` | Missing credentials | Configure IAM role or credentials |

## Cost Optimization

1. **Choose the right model**: Claude 3 Haiku is fastest and cheapest, Opus is most capable but expensive
2. **Enable anonymization**: Reduces data sent to the model
3. **Set appropriate token limits**: Adjust `ai_max_tokens` based on your needs
4. **Use regional endpoints**: Deploy in the same region as Bedrock

## Security Best Practices

1. **Use IAM roles** instead of static credentials
2. **Enable data anonymization** to protect sensitive information
3. **Limit model access** to only required models
4. **Use VPC endpoints** for private connectivity
5. **Enable CloudTrail logging** for audit trails
6. **Apply least privilege** IAM policies

## Monitoring

Monitor Bedrock usage via:
- AWS CloudWatch metrics
- AWS Cost Explorer
- Application logs (structured logging with token usage)

```python
# Token usage is tracked
engine = BedrockEngine(config)
await engine.analyze_incident(...)
print(f"Total tokens used: {engine.token_usage.total_tokens}")
```

## Troubleshooting

### Model Access Issues

```bash
# Check model access status
aws bedrock list-foundation-models --region us-east-1 --query 'modelSummaries[?modelId==`anthropic.claude-3-sonnet-20240229-v1:0`]'
```

### Authentication Issues

```bash
# Verify credentials
aws sts get-caller-identity

# Test Bedrock access
aws bedrock-runtime invoke-model \
  --model-id anthropic.claude-3-sonnet-20240229-v1:0 \
  --body '{"anthropic_version":"bedrock-2023-05-31","max_tokens":10,"messages":[{"role":"user","content":"Hello"}]}' \
  --content-type application/json \
  --accept application/json \
  output.json
```

### Health Check

```python
from agent.ai_engine import BedrockEngine
from agent.ai_engine.bedrock_engine import BedrockConfig

engine = BedrockEngine(BedrockConfig())
await engine.initialize()
is_healthy = await engine.health_check()
print(f"Bedrock connection healthy: {is_healthy}")
```
