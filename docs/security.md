# Security & Authentication Guide

KubeAI-Ops provides comprehensive security features including RBAC, OIDC authentication, API keys, and privacy controls. This guide covers setup and best practices.

## Authentication Methods

KubeAI-Ops supports multiple authentication methods:

| Method | Use Case | Configuration |
|--------|----------|---------------|
| **OIDC/SSO** | Enterprise users, dashboards | IdP integration |
| **API Keys** | Service-to-service, CLI | Generated keys |
| **Both** | Combined human + service access | Recommended for production |

## OIDC/SSO Authentication

### Supported Providers

- **Okta**
- **Azure AD**
- **Google Workspace**
- **Auth0**
- **Keycloak**
- Any OIDC-compliant provider

### Configuration

```yaml
auth:
  enabled: true
  provider: "oidc"

  oidc:
    issuer_url: "https://your-idp.com"
    client_id: "${OIDC_CLIENT_ID}"
    client_secret: "${OIDC_CLIENT_SECRET}"

    # Redirect URIs (configure in IdP)
    redirect_uri: "https://kubeai.your-domain.com/auth/callback"
    logout_redirect_uri: "https://kubeai.your-domain.com"

    # Scopes to request
    scopes:
      - "openid"
      - "profile"
      - "email"
      - "groups"  # For RBAC mapping

    # Token settings
    token_expiry_seconds: 3600
    refresh_enabled: true

    # Claims mapping
    claims:
      username: "preferred_username"
      email: "email"
      groups: "groups"
      name: "name"
```

### Okta Setup

1. **Create Application**
   - Applications > Create App Integration
   - OIDC > Web Application
   - Sign-in redirect: `https://kubeai.your-domain.com/auth/callback`
   - Sign-out redirect: `https://kubeai.your-domain.com`

2. **Configure Groups**
   - Directory > Groups > Create groups for roles
   - `kubeai-admins`, `kubeai-operators`, `kubeai-viewers`

3. **Assign Groups to App**
   - Applications > KubeAI-Ops > Assignments
   - Assign groups

```yaml
auth:
  oidc:
    issuer_url: "https://your-org.okta.com"
    client_id: "0oa..."
    client_secret: "${OKTA_CLIENT_SECRET}"
```

### Azure AD Setup

1. **Register Application**
   - Azure Portal > App Registrations > New
   - Redirect URI: Web, `https://kubeai.your-domain.com/auth/callback`

2. **Configure Permissions**
   - API Permissions > Add > Microsoft Graph
   - `openid`, `profile`, `email`, `User.Read`

3. **Create Groups**
   - Azure AD > Groups > New group
   - Assign users to groups

```yaml
auth:
  oidc:
    issuer_url: "https://login.microsoftonline.com/{tenant-id}/v2.0"
    client_id: "${AZURE_CLIENT_ID}"
    client_secret: "${AZURE_CLIENT_SECRET}"
```

### Google Workspace Setup

1. **Create OAuth Client**
   - Google Cloud Console > APIs & Services > Credentials
   - Create OAuth Client ID > Web application
   - Redirect URI: `https://kubeai.your-domain.com/auth/callback`

2. **Enable Admin SDK** (for groups)
   - APIs & Services > Enable Admin SDK

```yaml
auth:
  oidc:
    issuer_url: "https://accounts.google.com"
    client_id: "${GOOGLE_CLIENT_ID}"
    client_secret: "${GOOGLE_CLIENT_SECRET}"
```

## API Key Authentication

### Generating API Keys

```bash
# Via CLI
kubeai auth create-api-key --name "ci-pipeline" --role operator

# Output:
# API Key created successfully
# Key: kubeai_sk_abc123...
# Name: ci-pipeline
# Role: operator
# WARNING: Store this key securely. It won't be shown again.
```

### Configuration

```yaml
auth:
  api_keys:
    enabled: true

    # Key storage (database recommended for production)
    storage: "database"  # or "config" for static keys

    # Static keys (for simple setups)
    static_keys:
      - key: "${API_KEY_CI}"
        name: "ci-pipeline"
        role: "operator"
      - key: "${API_KEY_MONITORING}"
        name: "monitoring"
        role: "viewer"

    # Key settings
    key_prefix: "kubeai_sk_"
    hash_algorithm: "sha256"
```

### Using API Keys

```bash
# In HTTP header
curl -H "Authorization: Bearer kubeai_sk_abc123..." \
  https://kubeai.your-domain.com/api/v1/incidents

# Or X-API-Key header
curl -H "X-API-Key: kubeai_sk_abc123..." \
  https://kubeai.your-domain.com/api/v1/incidents
```

### Key Rotation

```bash
# Rotate a key (generates new key, invalidates old)
kubeai auth rotate-api-key --name "ci-pipeline"

# List keys
kubeai auth list-api-keys

# Revoke a key
kubeai auth revoke-api-key --name "ci-pipeline"
```

## Role-Based Access Control (RBAC)

### Built-in Roles

| Role | Description | Permissions |
|------|-------------|-------------|
| **Admin** | Full access | All operations |
| **Operator** | Incident management | View, acknowledge, resolve, remediate |
| **Viewer** | Read-only access | View incidents, analytics |
| **Service** | API access only | Webhook, metrics endpoints |

### Role Permissions Matrix

| Permission | Admin | Operator | Viewer | Service |
|------------|-------|----------|--------|---------|
| View incidents | Y | Y | Y | Y |
| View analytics | Y | Y | Y | N |
| Acknowledge incident | Y | Y | N | N |
| Resolve incident | Y | Y | N | N |
| Execute remediation | Y | Y | N | N |
| Approve remediation | Y | N | N | N |
| Manage users | Y | N | N | N |
| Manage settings | Y | N | N | N |
| API webhooks | Y | Y | N | Y |

### Configuration

```yaml
rbac:
  enabled: true

  # Role definitions
  roles:
    admin:
      permissions:
        - "*"

    operator:
      permissions:
        - "incidents:read"
        - "incidents:write"
        - "incidents:acknowledge"
        - "incidents:resolve"
        - "remediation:execute"
        - "analytics:read"
        - "services:read"

    viewer:
      permissions:
        - "incidents:read"
        - "analytics:read"
        - "services:read"

    service:
      permissions:
        - "webhooks:write"
        - "metrics:read"
        - "health:read"

  # Group to role mapping (for OIDC)
  group_mapping:
    "kubeai-admins": "admin"
    "kubeai-operators": "operator"
    "kubeai-viewers": "viewer"
    "platform-team": "operator"
    "developers": "viewer"

  # Default role for authenticated users without group
  default_role: "viewer"
```

### Custom Roles

```yaml
rbac:
  roles:
    # Custom role: Can view and acknowledge but not resolve
    triage:
      permissions:
        - "incidents:read"
        - "incidents:acknowledge"
        - "analytics:read"

    # Custom role: Read-only with remediation approval
    approver:
      permissions:
        - "incidents:read"
        - "remediation:approve"
```

## Privacy & Compliance

### PII Redaction

Automatically redact sensitive information from logs and AI analysis.

```yaml
privacy:
  pii_redaction:
    enabled: true

    # Built-in patterns
    patterns:
      - email
      - phone
      - ssn
      - credit_card
      - ip_address
      - api_key

    # Custom patterns
    custom_patterns:
      - name: "employee_id"
        pattern: "EMP-[0-9]{6}"
        replacement: "[EMPLOYEE_ID]"
      - name: "internal_ip"
        pattern: "10\\.[0-9]+\\.[0-9]+\\.[0-9]+"
        replacement: "[INTERNAL_IP]"

    # Fields to always redact
    redact_fields:
      - "password"
      - "secret"
      - "token"
      - "api_key"
      - "authorization"

    # Exclude from redaction (for debugging)
    exclude_services:
      - "monitoring-internal"
```

### Data Retention

```yaml
privacy:
  retention:
    enabled: true

    # Incident data retention
    incidents:
      resolved_days: 90
      closed_days: 365

    # Log data retention
    logs:
      days: 30

    # Metrics retention
    metrics:
      days: 90

    # Audit logs (longer retention)
    audit:
      days: 365

    # Automatic cleanup
    cleanup:
      enabled: true
      schedule: "0 2 * * *"  # 2 AM daily
```

### Audit Logging

```yaml
privacy:
  audit:
    enabled: true

    # Events to log
    events:
      - "auth.login"
      - "auth.logout"
      - "auth.failed"
      - "incident.created"
      - "incident.acknowledged"
      - "incident.resolved"
      - "remediation.approved"
      - "remediation.executed"
      - "settings.changed"
      - "user.created"
      - "user.deleted"
      - "api_key.created"
      - "api_key.revoked"

    # Include in audit log
    include:
      - user_id
      - ip_address
      - user_agent
      - request_id
      - timestamp
      - action
      - resource
      - changes

    # Audit log destination
    destination: "database"  # or "file", "syslog", "cloudwatch"

    # Export for compliance
    export:
      enabled: true
      format: "json"
      destination: "s3://your-bucket/audit-logs/"
```

## Network Security

### TLS Configuration

```yaml
security:
  tls:
    enabled: true
    cert_file: "/etc/kubeai/tls/tls.crt"
    key_file: "/etc/kubeai/tls/tls.key"

    # TLS version
    min_version: "1.2"
    max_version: "1.3"

    # Cipher suites (TLS 1.2)
    ciphers:
      - "TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384"
      - "TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256"
```

### Rate Limiting

```yaml
security:
  rate_limiting:
    enabled: true

    # Global rate limit
    global:
      requests_per_second: 100
      burst: 200

    # Per-client rate limit
    per_client:
      requests_per_second: 10
      burst: 20

    # Endpoint-specific limits
    endpoints:
      "/api/v1/incidents":
        requests_per_second: 50
      "/api/v1/remediation/execute":
        requests_per_second: 5
      "/webhook/alertmanager":
        requests_per_second: 100
```

### CORS Configuration

```yaml
security:
  cors:
    enabled: true
    allowed_origins:
      - "https://kubeai.your-domain.com"
      - "https://grafana.your-domain.com"
    allowed_methods:
      - "GET"
      - "POST"
      - "PUT"
      - "DELETE"
    allowed_headers:
      - "Authorization"
      - "Content-Type"
      - "X-API-Key"
    max_age: 3600
```

## Kubernetes Security

### Pod Security

```yaml
# Kubernetes deployment security context
securityContext:
  runAsNonRoot: true
  runAsUser: 1000
  runAsGroup: 1000
  fsGroup: 1000
  readOnlyRootFilesystem: true
  allowPrivilegeEscalation: false
  capabilities:
    drop:
      - ALL
```

### Service Account

```yaml
# Minimal RBAC for AI agent
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: kubeai-agent
rules:
  # Read pods, deployments, events
  - apiGroups: ["", "apps"]
    resources: ["pods", "deployments", "events", "services"]
    verbs: ["get", "list", "watch"]

  # Execute remediations
  - apiGroups: [""]
    resources: ["pods"]
    verbs: ["delete"]  # For pod restart

  - apiGroups: ["apps"]
    resources: ["deployments/scale"]
    verbs: ["patch"]  # For scaling

  # Read logs
  - apiGroups: [""]
    resources: ["pods/log"]
    verbs: ["get"]
```

### Network Policies

```yaml
# Allow only necessary traffic
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: kubeai-agent
spec:
  podSelector:
    matchLabels:
      app: kubeai-agent
  policyTypes:
    - Ingress
    - Egress
  ingress:
    # Allow from ingress controller
    - from:
        - namespaceSelector:
            matchLabels:
              name: ingress-nginx
      ports:
        - port: 8000
    # Allow from Prometheus
    - from:
        - namespaceSelector:
            matchLabels:
              name: monitoring
      ports:
        - port: 8000
  egress:
    # Allow to AI APIs
    - to:
        - ipBlock:
            cidr: 0.0.0.0/0
      ports:
        - port: 443
    # Allow to Kubernetes API
    - to:
        - ipBlock:
            cidr: 10.0.0.0/8
      ports:
        - port: 443
    # Allow to PostgreSQL
    - to:
        - podSelector:
            matchLabels:
              app: postgresql
      ports:
        - port: 5432
```

## Security Best Practices

### Secrets Management

1. **Never commit secrets to Git**
   - Use environment variables
   - Use Kubernetes Secrets
   - Use external secret managers (Vault, AWS Secrets Manager)

2. **Rotate secrets regularly**
   - API keys: 90 days
   - OIDC client secrets: 180 days
   - Database passwords: 90 days

3. **Use least privilege**
   - Minimal IAM permissions
   - Minimal RBAC permissions
   - Minimal network access

### Checklist

- [ ] Enable TLS for all endpoints
- [ ] Configure OIDC authentication
- [ ] Set up RBAC with appropriate roles
- [ ] Enable PII redaction
- [ ] Configure audit logging
- [ ] Set up data retention policies
- [ ] Apply network policies
- [ ] Use security contexts for pods
- [ ] Enable rate limiting
- [ ] Configure CORS properly
- [ ] Rotate secrets regularly
- [ ] Review and minimize permissions

## Troubleshooting

### Common Issues

**OIDC Login Fails**
- Verify issuer URL is correct
- Check redirect URI matches IdP configuration
- Verify client ID and secret

**API Key Rejected**
- Check key hasn't been revoked
- Verify key format (prefix)
- Check key has required permissions

**Permission Denied**
- Verify user's group membership
- Check group-to-role mapping
- Review role permissions

### Debug Mode

```yaml
auth:
  debug: true  # Enable auth debug logging
```

```bash
# Check user permissions
kubeai auth whoami

# Test permission
kubeai auth can-i remediation:execute
```
