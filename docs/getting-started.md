# Getting Started Guide

This guide walks you through setting up the GitOps Platform from scratch, whether you are deploying locally for development or setting up the full AWS infrastructure.

## Table of Contents

- [Prerequisites](#prerequisites)
- [AWS Account Setup](#aws-account-setup)
- [Local Tools Installation](#local-tools-installation)
- [Repository Clone](#repository-clone)
- [Environment Configuration](#environment-configuration)
- [First Deployment Walkthrough](#first-deployment-walkthrough)

## Prerequisites

Before getting started, ensure you have the following:

### Required Knowledge

- Basic understanding of Kubernetes concepts
- Familiarity with Docker and containerization
- Basic AWS knowledge (for cloud deployment)
- Git version control

### Hardware Requirements

| Environment | CPU | Memory | Disk |
|-------------|-----|--------|------|
| Local Development | 4 cores | 8GB | 20GB free |
| CI/CD Runner | 2 cores | 4GB | 10GB |

### Software Requirements

| Tool | Minimum Version | Purpose |
|------|-----------------|---------|
| Docker | 20.10+ | Container runtime |
| kubectl | 1.28+ | Kubernetes CLI |
| Kind | 0.20+ | Local Kubernetes |
| Helm | 3.12+ | Kubernetes package manager |
| Terraform | 1.5+ | Infrastructure as Code |
| Terragrunt | 0.50+ | Terraform wrapper |
| AWS CLI | 2.0+ | AWS management |
| Python | 3.11+ | Service development |
| Node.js | 18+ | Dashboard development |
| Git | 2.0+ | Version control |

## AWS Account Setup

### 1. Create AWS Account (if needed)

If you do not have an AWS account:

1. Go to [aws.amazon.com](https://aws.amazon.com)
2. Click "Create an AWS Account"
3. Follow the signup process
4. Enable MFA on root account (strongly recommended)

### 2. Create IAM User for Terraform

Create a dedicated IAM user for Terraform with programmatic access:

```bash
# Create the user
aws iam create-user --user-name terraform-gitops

# Attach administrator policy (for initial setup)
# Note: In production, use a more restrictive policy
aws iam attach-user-policy \
  --user-name terraform-gitops \
  --policy-arn arn:aws:iam::aws:policy/AdministratorAccess

# Create access keys
aws iam create-access-key --user-name terraform-gitops
```

Save the `AccessKeyId` and `SecretAccessKey` securely.

### 3. Configure AWS CLI

```bash
# Configure credentials
aws configure --profile gitops

# Enter when prompted:
# AWS Access Key ID: [from step above]
# AWS Secret Access Key: [from step above]
# Default region name: us-east-1
# Default output format: json

# Set as default profile
export AWS_PROFILE=gitops
```

### 4. Create S3 Backend for Terraform State

```bash
# Create S3 bucket for Terraform state
aws s3api create-bucket \
  --bucket gitops-platform-tfstate-$(aws sts get-caller-identity --query Account --output text) \
  --region us-east-1

# Enable versioning
aws s3api put-bucket-versioning \
  --bucket gitops-platform-tfstate-$(aws sts get-caller-identity --query Account --output text) \
  --versioning-configuration Status=Enabled

# Enable encryption
aws s3api put-bucket-encryption \
  --bucket gitops-platform-tfstate-$(aws sts get-caller-identity --query Account --output text) \
  --server-side-encryption-configuration '{
    "Rules": [
      {
        "ApplyServerSideEncryptionByDefault": {
          "SSEAlgorithm": "AES256"
        }
      }
    ]
  }'

# Create DynamoDB table for state locking
aws dynamodb create-table \
  --table-name gitops-platform-tfstate-lock \
  --attribute-definitions AttributeName=LockID,AttributeType=S \
  --key-schema AttributeName=LockID,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST \
  --region us-east-1
```

### 5. Set Up Route53 Hosted Zone (Optional)

For custom domain names:

```bash
# Create hosted zone
aws route53 create-hosted-zone \
  --name gitops.example.com \
  --caller-reference $(date +%s)

# Note the nameservers and update your domain registrar
```

### 6. Request ACM Certificate (Optional)

For HTTPS:

```bash
# Request certificate
aws acm request-certificate \
  --domain-name "*.gitops.example.com" \
  --validation-method DNS \
  --region us-east-1

# Follow DNS validation steps in AWS Console
```

## Local Tools Installation

### macOS (Homebrew)

```bash
# Install Homebrew if not present
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# Install all required tools
brew install \
  docker \
  kubectl \
  kind \
  helm \
  terraform \
  terragrunt \
  awscli \
  python@3.11 \
  node@18 \
  git \
  jq \
  yq

# Install Docker Desktop (includes Docker and Docker Compose)
brew install --cask docker

# Start Docker Desktop
open -a Docker
```

### Linux (Ubuntu/Debian)

```bash
# Update package list
sudo apt-get update

# Install prerequisites
sudo apt-get install -y \
  apt-transport-https \
  ca-certificates \
  curl \
  gnupg \
  lsb-release \
  software-properties-common

# Install Docker
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh
sudo usermod -aG docker $USER

# Install kubectl
curl -LO "https://dl.k8s.io/release/$(curl -L -s https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl"
sudo install -o root -g root -m 0755 kubectl /usr/local/bin/kubectl

# Install Kind
curl -Lo ./kind https://kind.sigs.k8s.io/dl/v0.20.0/kind-linux-amd64
sudo install -o root -g root -m 0755 kind /usr/local/bin/kind

# Install Helm
curl https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash

# Install Terraform
wget -O- https://apt.releases.hashicorp.com/gpg | sudo gpg --dearmor -o /usr/share/keyrings/hashicorp-archive-keyring.gpg
echo "deb [signed-by=/usr/share/keyrings/hashicorp-archive-keyring.gpg] https://apt.releases.hashicorp.com $(lsb_release -cs) main" | sudo tee /etc/apt/sources.list.d/hashicorp.list
sudo apt-get update && sudo apt-get install terraform

# Install Terragrunt
TERRAGRUNT_VERSION=$(curl -s https://api.github.com/repos/gruntwork-io/terragrunt/releases/latest | jq -r .tag_name)
wget https://github.com/gruntwork-io/terragrunt/releases/download/${TERRAGRUNT_VERSION}/terragrunt_linux_amd64
sudo install -o root -g root -m 0755 terragrunt_linux_amd64 /usr/local/bin/terragrunt

# Install AWS CLI v2
curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip"
unzip awscliv2.zip
sudo ./aws/install

# Install Python 3.11
sudo add-apt-repository ppa:deadsnakes/ppa
sudo apt-get update
sudo apt-get install -y python3.11 python3.11-venv python3-pip

# Install Node.js 18
curl -fsSL https://deb.nodesource.com/setup_18.x | sudo -E bash -
sudo apt-get install -y nodejs

# Install jq and yq
sudo apt-get install -y jq
sudo wget https://github.com/mikefarah/yq/releases/latest/download/yq_linux_amd64 -O /usr/local/bin/yq
sudo chmod +x /usr/local/bin/yq
```

### Windows (WSL2)

1. Install WSL2:
   ```powershell
   wsl --install -d Ubuntu
   ```

2. Install Docker Desktop for Windows with WSL2 backend

3. Follow the Linux instructions above inside WSL2

### Verify Installation

```bash
# Create verification script
cat << 'EOF' > verify-tools.sh
#!/bin/bash

echo "Checking required tools..."
echo ""

tools=(
  "docker:Docker:docker --version"
  "kubectl:Kubectl:kubectl version --client -o json | jq -r '.clientVersion.gitVersion'"
  "kind:Kind:kind version"
  "helm:Helm:helm version --short"
  "terraform:Terraform:terraform version -json | jq -r '.terraform_version'"
  "terragrunt:Terragrunt:terragrunt --version | head -1"
  "aws:AWS CLI:aws --version | cut -d' ' -f1"
  "python3:Python:python3 --version"
  "node:Node.js:node --version"
  "git:Git:git --version"
)

all_passed=true

for tool in "${tools[@]}"; do
  IFS=':' read -r cmd name version_cmd <<< "$tool"
  if command -v $cmd &> /dev/null; then
    version=$(eval $version_cmd 2>/dev/null || echo "installed")
    printf "%-15s %-20s %s\n" "[OK]" "$name" "$version"
  else
    printf "%-15s %-20s %s\n" "[MISSING]" "$name" "not found"
    all_passed=false
  fi
done

echo ""
if [ "$all_passed" = true ]; then
  echo "All required tools are installed!"
else
  echo "Some tools are missing. Please install them before continuing."
  exit 1
fi
EOF

chmod +x verify-tools.sh
./verify-tools.sh
```

## Repository Clone

### Clone the Repository

```bash
# Clone via HTTPS
git clone https://github.com/sharankumarreddyk/kubeai-ops.git

# Or via SSH (recommended)
git clone git@github.com:sharankumarreddyk/kubeai-ops.git

# Navigate to the project
cd gitops-platform
```

### Repository Structure Overview

```
gitops-platform/
├── services/                 # Microservices source code
├── ai-incident-agent/        # AI incident agent
├── incident-dashboard/       # SvelteKit dashboard
├── terraform/                # Infrastructure as Code
├── kubernetes/               # Kubernetes manifests
├── argocd/                   # ArgoCD configuration
├── observability/            # Monitoring stack
├── ci-cd/                    # CI/CD pipelines
├── local-dev/                # Local development setup
├── docs/                     # Documentation
└── README.md
```

## Environment Configuration

### 1. Create Environment Files

```bash
# Create .env file from example
cp .env.example .env

# Edit with your values
vim .env
```

### 2. Configure Environment Variables

Create or update `.env` with the following:

```bash
# Environment
ENVIRONMENT=development

# AWS Configuration
AWS_REGION=us-east-1
AWS_ACCOUNT_ID=123456789012

# Database
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/gitops
REDIS_URL=redis://localhost:6379

# Authentication
JWT_SECRET_KEY=your-super-secret-jwt-key-change-in-production
JWT_ALGORITHM=HS256
JWT_EXPIRATION_HOURS=24

# AI Agent
ANTHROPIC_API_KEY=your-anthropic-api-key

# Observability
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317

# Notification Services
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/xxx
PAGERDUTY_ROUTING_KEY=your-routing-key

# Local Development
COMPOSE_PROJECT_NAME=gitops
```

### 3. Configure Terraform Backend

Update `terraform/backend.tf`:

```hcl
terraform {
  backend "s3" {
    bucket         = "gitops-platform-tfstate-YOUR_ACCOUNT_ID"
    key            = "terraform.tfstate"
    region         = "us-east-1"
    dynamodb_table = "gitops-platform-tfstate-lock"
    encrypt        = true
  }
}
```

### 4. Configure Terragrunt

Update `terraform/terragrunt.hcl`:

```hcl
remote_state {
  backend = "s3"
  config = {
    bucket         = "gitops-platform-tfstate-${get_aws_account_id()}"
    key            = "${path_relative_to_include()}/terraform.tfstate"
    region         = "us-east-1"
    dynamodb_table = "gitops-platform-tfstate-lock"
    encrypt        = true
  }
}

inputs = {
  aws_region = "us-east-1"
  project    = "gitops-platform"
}
```

## First Deployment Walkthrough

### Option A: Local Development (Recommended First)

The quickest way to get started is with local development:

```bash
# Navigate to local-dev directory
cd local-dev

# Run the setup script
./setup.sh
```

This automated script will:

1. **Check Prerequisites**: Verify all required tools are installed
2. **Start Docker Services**: Launch PostgreSQL, Redis, LocalStack, Prometheus, Grafana
3. **Create Kind Cluster**: Set up a 3-node Kubernetes cluster
4. **Install Ingress**: Deploy NGINX ingress controller
5. **Build Images**: Build and push service images to local registry
6. **Deploy Services**: Apply Kubernetes manifests
7. **Configure Hosts**: Optionally update `/etc/hosts`

After setup completes (approximately 5-10 minutes):

```bash
# Verify cluster is running
kubectl get nodes
kubectl get pods -A

# Access services
open http://localhost:3000  # Grafana (admin/admin)
open http://localhost:9090  # Prometheus
```

### Option B: AWS Infrastructure Deployment

For production or staging environments:

#### Step 1: Deploy Network Infrastructure

```bash
cd terraform/environments/dev

# Initialize Terraform
terragrunt init

# Review the plan
terragrunt plan

# Apply (this takes ~15-20 minutes)
terragrunt apply
```

#### Step 2: Configure kubectl for EKS

```bash
# Update kubeconfig
aws eks update-kubeconfig \
  --region us-east-1 \
  --name gitops-platform-dev \
  --alias gitops-dev

# Verify connection
kubectl get nodes
```

#### Step 3: Install ArgoCD

```bash
# Apply ArgoCD installation
kubectl apply -k argocd/install

# Wait for ArgoCD to be ready
kubectl wait --for=condition=available \
  deployment/argocd-server \
  -n argocd \
  --timeout=300s

# Get initial admin password
ARGOCD_PASSWORD=$(kubectl -n argocd get secret argocd-initial-admin-secret \
  -o jsonpath="{.data.password}" | base64 -d)
echo "ArgoCD admin password: $ARGOCD_PASSWORD"

# Port forward to access UI
kubectl port-forward svc/argocd-server -n argocd 8443:443 &

# Access ArgoCD
open https://localhost:8443
```

#### Step 4: Deploy Applications via ArgoCD

```bash
# Login to ArgoCD CLI
argocd login localhost:8443 --insecure --username admin --password $ARGOCD_PASSWORD

# Apply ArgoCD projects
kubectl apply -f argocd/projects/

# Apply ApplicationSets for automatic deployment
kubectl apply -f argocd/applicationsets/

# Or deploy individual applications
kubectl apply -f argocd/applications/api-gateway/dev.yaml
kubectl apply -f argocd/applications/order-service/dev.yaml
kubectl apply -f argocd/applications/notification-service/dev.yaml
```

#### Step 5: Verify Deployment

```bash
# Check application status in ArgoCD
argocd app list

# Check pods are running
kubectl get pods -n development

# Check services
kubectl get svc -n development

# Get ingress URL
kubectl get ingress -n development
```

### Option C: Hybrid Approach

For testing cloud services locally:

```bash
# Start local infrastructure
cd local-dev
docker-compose up -d

# Point services to local infrastructure but deploy to Kind
./setup.sh --skip-docker

# Test individual services
cd ../services/api-gateway
pip install -r requirements.txt
uvicorn app.main:app --reload
```

## Next Steps

After completing the first deployment:

1. **Explore the Dashboard**: Access Grafana at http://localhost:3000 and explore pre-configured dashboards
2. **Test the API**: Send requests to the API Gateway
3. **Install the CLI**: `pip install kubeai-ops-cli` and run `kubeai status`
4. **Review ArgoCD**: Understand the GitOps workflow
5. **Read Architecture Docs**: Deep dive into [Architecture Overview](architecture.md)
6. **Set Up Local Development**: Follow the [Local Development Guide](local-development.md)
7. **Configure AI Engines**: See [AI Engines Guide](ai-engines.md) for multi-engine setup
8. **Set Up Integrations**: See [Integrations Guide](integrations.md) for ChatOps and external services
9. **Review Security**: See [Security Guide](security.md) for RBAC and authentication

## Troubleshooting First Deployment

### Common Issues

#### Docker Not Running

```bash
# macOS
open -a Docker

# Linux
sudo systemctl start docker
```

#### Kind Cluster Creation Fails

```bash
# Delete existing cluster
kind delete cluster --name gitops-local

# Check Docker resources
docker system df
docker system prune -f

# Retry
kind create cluster --config local-dev/kind-config.yaml
```

#### Terraform State Lock

```bash
# Force unlock (use with caution)
terragrunt force-unlock LOCK_ID
```

#### Pods Not Starting

```bash
# Check pod status
kubectl describe pod POD_NAME -n NAMESPACE

# Check logs
kubectl logs POD_NAME -n NAMESPACE

# Check events
kubectl get events -n NAMESPACE --sort-by='.lastTimestamp'
```

---

## Related Documentation

### Core Guides
- [Architecture Overview](architecture.md)
- [Local Development Guide](local-development.md)
- [Main README](../README.md)

### Configuration Guides
- [AI Engines Guide](ai-engines.md) - Configure Claude, OpenAI, Ollama, Bedrock
- [Integrations Guide](integrations.md) - ChatOps, PagerDuty, Jira, and more
- [Security Guide](security.md) - RBAC, OIDC, authentication

### CLI Documentation
- [CLI README](../cli/README.md) - Command-line interface documentation

### Architecture Decision Records
- [ADR Index](adr/README.md) - All architecture decisions
