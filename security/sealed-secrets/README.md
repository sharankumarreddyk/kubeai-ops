# Sealed Secrets

Sealed Secrets is a Kubernetes controller and tool for one-way encrypted Secrets. This allows you to store encrypted secrets in Git safely.

## Overview

Traditional Kubernetes Secrets are only base64-encoded, not encrypted. This means storing them in Git repositories exposes sensitive data. Sealed Secrets solves this by providing:

- **Asymmetric encryption**: Secrets are encrypted with a public key and can only be decrypted by the controller's private key
- **GitOps-friendly**: Encrypted SealedSecrets can be safely committed to Git
- **Scoped secrets**: Control where a secret can be used (strict, namespace-wide, or cluster-wide)

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                           Developer Workflow                             │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│   1. Create Secret YAML     2. Encrypt with kubeseal     3. Commit      │
│   ┌──────────────────┐      ┌──────────────────────┐     ┌──────────┐   │
│   │ apiVersion: v1   │      │ kubeseal --format    │     │   Git    │   │
│   │ kind: Secret     │ ───► │ yaml < secret.yaml   │ ──► │  Repo    │   │
│   │ data:            │      │ > sealed-secret.yaml │     │          │   │
│   │   password: xxx  │      └──────────────────────┘     └──────────┘   │
│   └──────────────────┘                                                   │
│                                                                          │
└─────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                           Cluster Workflow                               │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│   4. Apply SealedSecret    5. Controller Decrypts    6. Secret Created  │
│   ┌──────────────────┐     ┌────────────────────┐    ┌───────────────┐  │
│   │ SealedSecret     │     │ Sealed Secrets     │    │ Secret        │  │
│   │ (encrypted)      │ ──► │ Controller         │ ─► │ (decrypted)   │  │
│   │                  │     │ [private key]      │    │               │  │
│   └──────────────────┘     └────────────────────┘    └───────────────┘  │
│                                                                          │
└─────────────────────────────────────────────────────────────────────────┘
```

## Installation

### Prerequisites

- Kubernetes cluster 1.16+
- kubectl configured
- kubeseal CLI tool

### Install kubeseal CLI

```bash
# macOS
brew install kubeseal

# Linux (amd64)
KUBESEAL_VERSION="0.24.0"
wget "https://github.com/bitnami-labs/sealed-secrets/releases/download/v${KUBESEAL_VERSION}/kubeseal-${KUBESEAL_VERSION}-linux-amd64.tar.gz"
tar xfz kubeseal-${KUBESEAL_VERSION}-linux-amd64.tar.gz
sudo install -m 755 kubeseal /usr/local/bin/kubeseal

# Verify installation
kubeseal --version
```

### Install the Controller

```bash
# Using the manifests in this directory
kubectl apply -f sealed-secrets-controller.yaml

# Or using Helm
helm repo add sealed-secrets https://bitnami-labs.github.io/sealed-secrets
helm install sealed-secrets sealed-secrets/sealed-secrets \
  --namespace sealed-secrets \
  --create-namespace
```

## Usage

### Create a SealedSecret

1. **Create a regular Secret YAML** (do NOT apply to cluster):

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: my-secret
  namespace: my-namespace
type: Opaque
stringData:
  username: admin
  password: supersecretpassword
```

2. **Encrypt with kubeseal**:

```bash
# Online mode (fetches key from cluster)
kubeseal --format yaml < secret.yaml > sealed-secret.yaml

# Offline mode (uses local certificate)
kubeseal --cert pub-cert.pem --format yaml < secret.yaml > sealed-secret.yaml
```

3. **Delete the original secret.yaml** (NEVER commit unencrypted secrets!)

4. **Commit the sealed-secret.yaml to Git**

5. **Apply the SealedSecret**:

```bash
kubectl apply -f sealed-secret.yaml
```

### Fetch the Public Certificate

```bash
# Save certificate for offline use
kubeseal --fetch-cert \
  --controller-name=sealed-secrets-controller \
  --controller-namespace=sealed-secrets \
  > pub-cert.pem
```

### Scoping Options

| Scope | Description | Use Case |
|-------|-------------|----------|
| `strict` (default) | Name and namespace must match exactly | Most secrets |
| `namespace-wide` | Can rename within namespace | Templated deployments |
| `cluster-wide` | Can use in any namespace | Shared secrets |

```bash
# Create namespace-wide scoped secret
kubeseal --scope namespace-wide --format yaml < secret.yaml > sealed-secret.yaml

# Create cluster-wide scoped secret
kubeseal --scope cluster-wide --format yaml < secret.yaml > sealed-secret.yaml
```

## Key Management

### Backup Keys

**CRITICAL**: Back up the sealing keys to recover from cluster failure!

```bash
# Export all sealing keys
kubectl get secret -n sealed-secrets \
  -l sealedsecrets.bitnami.com/sealed-secrets-key \
  -o yaml > sealed-secrets-keys-backup.yaml

# Store securely (e.g., in a vault, encrypted backup)
```

### Restore Keys

```bash
# Restore keys to a new cluster
kubectl apply -f sealed-secrets-keys-backup.yaml

# Restart controller to load keys
kubectl rollout restart deployment -n sealed-secrets sealed-secrets-controller
```

### Key Rotation

Keys are automatically rotated every 30 days by default. Old keys are preserved to decrypt existing SealedSecrets.

```bash
# Force key rotation
kubectl annotate secret -n sealed-secrets \
  -l sealedsecrets.bitnami.com/sealed-secrets-key \
  sealedsecrets.bitnami.com/sealed-secrets-key-rotation=true --overwrite

# Re-encrypt existing SealedSecrets with new key
kubeseal --re-encrypt < old-sealed-secret.yaml > new-sealed-secret.yaml
```

## Best Practices

### Security

1. **Never commit unencrypted secrets** to Git
2. **Delete original Secret files** after sealing
3. **Use strict scope** unless you have a specific need for broader scopes
4. **Backup sealing keys** securely and regularly
5. **Rotate keys** periodically and re-encrypt secrets
6. **Limit access** to the sealed-secrets namespace

### GitOps Workflow

1. **Separate secrets repository** or directory with restricted access
2. **CI/CD integration**: Validate SealedSecrets in pipelines
3. **Naming conventions**: Use consistent naming (e.g., `<app>-<type>-sealed-secret.yaml`)
4. **Documentation**: Document what each secret contains (not the values!)

### Monitoring

```yaml
# Prometheus alerts for Sealed Secrets
groups:
  - name: sealed-secrets
    rules:
      - alert: SealedSecretsControllerDown
        expr: up{job="sealed-secrets-controller"} == 0
        for: 5m
        labels:
          severity: critical
        annotations:
          summary: Sealed Secrets controller is down

      - alert: SealedSecretDecryptionFailure
        expr: increase(sealed_secrets_controller_unseal_errors_total[5m]) > 0
        for: 1m
        labels:
          severity: warning
        annotations:
          summary: Failed to decrypt SealedSecret
```

## Troubleshooting

### Common Issues

**SealedSecret not decrypting:**
```bash
# Check controller logs
kubectl logs -n sealed-secrets -l app.kubernetes.io/name=sealed-secrets

# Verify secret scope matches
kubectl get sealedsecret <name> -n <namespace> -o yaml
```

**"no key could decrypt secret" error:**
- The sealing key may have been rotated or lost
- Re-encrypt with current key: `kubeseal --re-encrypt < old.yaml > new.yaml`

**Certificate expired:**
- Fetch a new certificate: `kubeseal --fetch-cert > pub-cert.pem`

### Useful Commands

```bash
# List all SealedSecrets
kubectl get sealedsecrets -A

# Describe SealedSecret (shows status)
kubectl describe sealedsecret <name> -n <namespace>

# Check if Secret was created
kubectl get secret <name> -n <namespace>

# View controller metrics
kubectl port-forward -n sealed-secrets svc/sealed-secrets-controller 8081:8081
curl localhost:8081/metrics
```

## References

- [Sealed Secrets Documentation](https://sealed-secrets.netlify.app/)
- [GitHub Repository](https://github.com/bitnami-labs/sealed-secrets)
- [Helm Chart](https://github.com/bitnami-labs/sealed-secrets/tree/main/helm/sealed-secrets)
