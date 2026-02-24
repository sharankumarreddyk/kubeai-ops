{{/*
=============================================================================
KubeAI-Ops Helm Chart - Template Helpers
=============================================================================
*/}}

{{/*
Expand the name of the chart.
*/}}
{{- define "kubeai-ops.name" -}}
{{- default .Chart.Name .Values.global.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
We truncate at 63 chars because some Kubernetes name fields are limited to this (by the DNS naming spec).
If release name contains chart name it will be used as a full name.
*/}}
{{- define "kubeai-ops.fullname" -}}
{{- if .Values.global.fullnameOverride }}
{{- .Values.global.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.global.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
Create chart name and version as used by the chart label.
*/}}
{{- define "kubeai-ops.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels
*/}}
{{- define "kubeai-ops.labels" -}}
helm.sh/chart: {{ include "kubeai-ops.chart" . }}
{{ include "kubeai-ops.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/part-of: kubeai-ops
{{- end }}

{{/*
Selector labels
*/}}
{{- define "kubeai-ops.selectorLabels" -}}
app.kubernetes.io/name: {{ include "kubeai-ops.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
AI Agent fullname
*/}}
{{- define "kubeai-ops.aiAgent.fullname" -}}
{{- printf "%s-ai-agent" (include "kubeai-ops.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
AI Agent labels
*/}}
{{- define "kubeai-ops.aiAgent.labels" -}}
{{ include "kubeai-ops.labels" . }}
app.kubernetes.io/component: ai-agent
{{- end }}

{{/*
AI Agent selector labels
*/}}
{{- define "kubeai-ops.aiAgent.selectorLabels" -}}
{{ include "kubeai-ops.selectorLabels" . }}
app.kubernetes.io/component: ai-agent
{{- end }}

{{/*
Dashboard fullname
*/}}
{{- define "kubeai-ops.dashboard.fullname" -}}
{{- printf "%s-dashboard" (include "kubeai-ops.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Dashboard labels
*/}}
{{- define "kubeai-ops.dashboard.labels" -}}
{{ include "kubeai-ops.labels" . }}
app.kubernetes.io/component: dashboard
{{- end }}

{{/*
Dashboard selector labels
*/}}
{{- define "kubeai-ops.dashboard.selectorLabels" -}}
{{ include "kubeai-ops.selectorLabels" . }}
app.kubernetes.io/component: dashboard
{{- end }}

{{/*
Create the name of the service account to use
*/}}
{{- define "kubeai-ops.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "kubeai-ops.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}

{{/*
AI Agent image
*/}}
{{- define "kubeai-ops.aiAgent.image" -}}
{{- $tag := default .Chart.AppVersion .Values.aiAgent.image.tag }}
{{- printf "%s:%s" .Values.aiAgent.image.repository $tag }}
{{- end }}

{{/*
Dashboard image
*/}}
{{- define "kubeai-ops.dashboard.image" -}}
{{- $tag := default .Chart.AppVersion .Values.dashboard.image.tag }}
{{- printf "%s:%s" .Values.dashboard.image.repository $tag }}
{{- end }}

{{/*
PostgreSQL host
*/}}
{{- define "kubeai-ops.postgresql.host" -}}
{{- if .Values.postgresql.enabled }}
{{- printf "%s-postgresql" (include "kubeai-ops.fullname" .) }}
{{- else }}
{{- .Values.postgresql.external.host }}
{{- end }}
{{- end }}

{{/*
PostgreSQL port
*/}}
{{- define "kubeai-ops.postgresql.port" -}}
{{- if .Values.postgresql.enabled }}
{{- 5432 }}
{{- else }}
{{- .Values.postgresql.external.port }}
{{- end }}
{{- end }}

{{/*
PostgreSQL database
*/}}
{{- define "kubeai-ops.postgresql.database" -}}
{{- if .Values.postgresql.enabled }}
{{- .Values.postgresql.auth.database }}
{{- else }}
{{- .Values.postgresql.external.database }}
{{- end }}
{{- end }}

{{/*
PostgreSQL username
*/}}
{{- define "kubeai-ops.postgresql.username" -}}
{{- if .Values.postgresql.enabled }}
{{- .Values.postgresql.auth.username }}
{{- else }}
{{- .Values.postgresql.external.username }}
{{- end }}
{{- end }}

{{/*
PostgreSQL secret name
*/}}
{{- define "kubeai-ops.postgresql.secretName" -}}
{{- if .Values.postgresql.enabled }}
{{- if .Values.postgresql.auth.existingSecret }}
{{- .Values.postgresql.auth.existingSecret }}
{{- else }}
{{- printf "%s-postgresql" (include "kubeai-ops.fullname" .) }}
{{- end }}
{{- else }}
{{- if .Values.postgresql.external.existingSecret }}
{{- .Values.postgresql.external.existingSecret }}
{{- else }}
{{- printf "%s-postgresql-external" (include "kubeai-ops.fullname" .) }}
{{- end }}
{{- end }}
{{- end }}

{{/*
PostgreSQL password key
*/}}
{{- define "kubeai-ops.postgresql.passwordKey" -}}
{{- if .Values.postgresql.enabled }}
{{- "password" }}
{{- else }}
{{- .Values.postgresql.external.passwordKey }}
{{- end }}
{{- end }}

{{/*
Prometheus URL
*/}}
{{- define "kubeai-ops.prometheus.url" -}}
{{- if .Values.prometheus.existing.enabled }}
{{- .Values.prometheus.existing.url }}
{{- else }}
{{- printf "http://prometheus-server.%s.svc.cluster.local:80" .Release.Namespace }}
{{- end }}
{{- end }}

{{/*
API Keys secret name
*/}}
{{- define "kubeai-ops.apiKeys.secretName" -}}
{{- if .Values.aiAgent.apiKeys.existingSecret }}
{{- .Values.aiAgent.apiKeys.existingSecret }}
{{- else }}
{{- printf "%s-api-keys" (include "kubeai-ops.fullname" .) }}
{{- end }}
{{- end }}

{{/*
Slack webhook secret name
*/}}
{{- define "kubeai-ops.slack.secretName" -}}
{{- if .Values.slack.webhook.existingSecret }}
{{- .Values.slack.webhook.existingSecret }}
{{- else }}
{{- printf "%s-slack" (include "kubeai-ops.fullname" .) }}
{{- end }}
{{- end }}

{{/*
PagerDuty secret name
*/}}
{{- define "kubeai-ops.pagerduty.secretName" -}}
{{- if .Values.pagerduty.config.existingSecret }}
{{- .Values.pagerduty.config.existingSecret }}
{{- else }}
{{- printf "%s-pagerduty" (include "kubeai-ops.fullname" .) }}
{{- end }}
{{- end }}

{{/*
Return true if a secret should be created for API keys
*/}}
{{- define "kubeai-ops.apiKeys.createSecret" -}}
{{- if and (not .Values.aiAgent.apiKeys.existingSecret) (or .Values.aiAgent.apiKeys.openaiApiKey .Values.aiAgent.apiKeys.anthropicApiKey) }}
{{- true }}
{{- end }}
{{- end }}

{{/*
Return true if a secret should be created for Slack webhook
*/}}
{{- define "kubeai-ops.slack.createSecret" -}}
{{- if and .Values.slack.enabled (not .Values.slack.webhook.existingSecret) .Values.slack.webhook.url }}
{{- true }}
{{- end }}
{{- end }}

{{/*
Return true if a secret should be created for PagerDuty
*/}}
{{- define "kubeai-ops.pagerduty.createSecret" -}}
{{- if and .Values.pagerduty.enabled (not .Values.pagerduty.config.existingSecret) .Values.pagerduty.config.routingKey }}
{{- true }}
{{- end }}
{{- end }}

{{/*
Image pull secrets
*/}}
{{- define "kubeai-ops.imagePullSecrets" -}}
{{- with .Values.global.imagePullSecrets }}
imagePullSecrets:
{{- toYaml . | nindent 2 }}
{{- end }}
{{- end }}

{{/*
Pod security context
*/}}
{{- define "kubeai-ops.podSecurityContext" -}}
{{- toYaml . | nindent 8 }}
{{- end }}

{{/*
Container security context
*/}}
{{- define "kubeai-ops.securityContext" -}}
{{- toYaml . | nindent 12 }}
{{- end }}
