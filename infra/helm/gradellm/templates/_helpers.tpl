{{- define "gradellm.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "gradellm.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name (include "gradellm.name" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}

{{- define "gradellm.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
{{ include "gradellm.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/part-of: gradellm
{{- end -}}

{{- define "gradellm.selectorLabels" -}}
app.kubernetes.io/name: {{ include "gradellm.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "gradellm.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{- default (include "gradellm.fullname" .) .Values.serviceAccount.name -}}
{{- else -}}
{{- default "default" .Values.serviceAccount.name -}}
{{- end -}}
{{- end -}}

{{- define "gradellm.image" -}}
{{- $repo := printf "%s/%s" .Values.image.registry .Values.image.repository -}}
{{- if .Values.image.digest -}}
{{- printf "%s@%s" $repo .Values.image.digest -}}
{{- else -}}
{{- printf "%s:%s" $repo (default .Chart.AppVersion .Values.image.tag) -}}
{{- end -}}
{{- end -}}

{{- define "gradellm.frontendImage" -}}
{{- printf "%s/%s:%s" .Values.image.registry .Values.frontend.image.repository (default .Chart.AppVersion .Values.frontend.image.tag) -}}
{{- end -}}

{{- define "gradellm.managedEnvNames" -}}
DJANGO_SETTINGS_MODULE DJANGO_ALLOWED_HOSTS CORS_ALLOWED_ORIGINS
DJANGO_CSRF_TRUSTED_ORIGINS DJANGO_ADMIN_ENABLED AWS_STORAGE_BUCKET_NAME
AWS_S3_REGION_NAME AWS_S3_ENDPOINT_URL GRADELLM_ALLOW_LOCAL_STORAGE
GRADELLM_LOG_LEVEL GRADELLM_DEFAULT_JUDGES GRADELLM_AGENTIC_JUDGES
GRADELLM_RUN_BUDGET_USD GRADELLM_AUTO_RELEASE GRADELLM_ENABLE_STEP_CACHE
GRADELLM_MAX_ASSET_BYTES GRADELLM_SANDBOX_PROVIDER GRADELLM_SANDBOX_IMAGE
GRADELLM_METRICS_NETWORKS GRADELLM_TRUSTED_PROXIES GRADELLM_JSON_LOGS
GRADELLM_METRICS_PORT GRADELLM_WORKER_HEARTBEAT_FILE GRADELLM_WORKER_POOL GRADELLM_WORKER_METRICS GRADELLM_WORKER_METRICS_PORT GRADELLM_POD_IP PROMETHEUS_MULTIPROC_DIR OTEL_EXPORTER_OTLP_ENDPOINT
OTEL_TRACES_SAMPLER_ARG OTEL_SERVICE_NAME
{{- end }}

{{- define "gradellm.env" -}}
- name: DJANGO_SETTINGS_MODULE
  value: {{ .Values.config.djangoSettingsModule | quote }}
- name: GRADELLM_POD_IP
  valueFrom: {fieldRef: {fieldPath: status.podIP}}
- name: DJANGO_ALLOWED_HOSTS
  value: {{ printf "%s,%s-api,$(GRADELLM_POD_IP),[$(GRADELLM_POD_IP)]" .Values.config.allowedHosts (include "gradellm.fullname" .) | quote }}
- name: CORS_ALLOWED_ORIGINS
  value: {{ .Values.config.corsAllowedOrigins | quote }}
- name: DJANGO_CSRF_TRUSTED_ORIGINS
  value: {{ .Values.config.csrfTrustedOrigins | quote }}
- name: DJANGO_ADMIN_ENABLED
  value: {{ .Values.config.adminEnabled | quote }}
{{- if not (or .Values.storage.bucket .Values.storage.allowLocal) }}
{{- fail "storage.bucket must name an object store, or storage.allowLocal must be true. Without one, a submission is written to the container that received it: unreadable by the worker that grades it, and gone when the pod restarts." }}
{{- end }}
{{- if .Values.storage.bucket }}
- name: AWS_STORAGE_BUCKET_NAME
  value: {{ .Values.storage.bucket | quote }}
- name: AWS_S3_REGION_NAME
  value: {{ .Values.storage.region | quote }}
{{- if .Values.storage.endpoint }}
- name: AWS_S3_ENDPOINT_URL
  value: {{ .Values.storage.endpoint | quote }}
{{- end }}
{{- else if .Values.storage.allowLocal }}
- name: GRADELLM_ALLOW_LOCAL_STORAGE
  value: "1"
{{- end }}
- name: GRADELLM_LOG_LEVEL
  value: {{ .Values.config.logLevel | quote }}
{{- if .Values.litellm.enabled }}
- name: LITELLM_BASE_URL
  value: http://{{ include "gradellm.fullname" . }}-litellm:4000/v1
- name: LITELLM_API_KEY
  valueFrom:
    secretKeyRef: {name: {{ .Values.litellm.existingSecret }}, key: LITELLM_MASTER_KEY}
- name: GRADELLM_AGENT_MODEL
  value: litellm:nvidia/nemotron-3.5-lightning:free
{{- end }}
- name: GRADELLM_DEFAULT_JUDGES
  value: {{ ternary "litellm,litellm-text" .Values.config.defaultJudges .Values.litellm.enabled | quote }}
- name: GRADELLM_AGENTIC_JUDGES
  value: {{ ternary "langgraph-agentic" .Values.config.agenticJudges .Values.litellm.enabled | quote }}
- name: GRADELLM_RUN_BUDGET_USD
  value: {{ .Values.config.runBudgetUsd | quote }}
- name: GRADELLM_AUTO_RELEASE
  value: {{ .Values.config.autoReleaseGrades | quote }}
- name: GRADELLM_ENABLE_STEP_CACHE
  value: {{ .Values.config.stepCache | quote }}
- name: GRADELLM_MAX_ASSET_BYTES
  value: {{ .Values.config.maxAssetBytes | quote }}
- name: GRADELLM_SANDBOX_PROVIDER
  value: {{ default "none" .sandboxProvider | quote }}
- name: GRADELLM_SANDBOX_IMAGE
  value: {{ printf "%s/%s:%s" .Values.image.registry .Values.sandbox.image.repository (default .Chart.AppVersion .Values.sandbox.image.tag) | quote }}
- name: GRADELLM_METRICS_NETWORKS
  value: {{ .Values.observability.metrics.allowedNetworks | quote }}
{{- with .Values.config.trustedProxies }}
- name: GRADELLM_TRUSTED_PROXIES
  value: {{ . | quote }}
{{- end }}
- name: GRADELLM_JSON_LOGS
  value: "1"
{{- if .Values.observability.metrics.enabled }}
- name: GRADELLM_METRICS_PORT
  value: {{ .Values.observability.metrics.port | quote }}
- name: PROMETHEUS_MULTIPROC_DIR
  value: /var/run/gradellm/metrics
{{- end }}
{{- if .Values.observability.tracing.enabled }}
- name: OTEL_EXPORTER_OTLP_ENDPOINT
  value: {{ .Values.observability.tracing.endpoint | quote }}
- name: OTEL_TRACES_SAMPLER_ARG
  value: {{ .Values.observability.tracing.sampleRatio | quote }}
- name: OTEL_SERVICE_NAME
  value: {{ include "gradellm.fullname" . }}
{{- end }}
{{- $managed := splitList " " (trim (include "gradellm.managedEnvNames" .) | replace "\n" " ") }}
{{- range $name, $value := .Values.config.extraEnv }}
{{- if has $name (list "DJANGO_EMAIL_HOST_PASSWORD" "DJANGO_EMAIL_HOST_USER") }}
{{- fail (printf "Supply %s via mail.existingSecret" $name) }}
{{- end }}
{{- if or (eq $name "KUBECONFIG") (hasPrefix "GRADELLM_KUBERNETES_" $name) (hasPrefix "GRADELLM_OPENSANDBOX_" $name) }}
{{- fail (printf "%s belongs in worker-only sandbox settings, not config.extraEnv" $name) }}
{{- end }}
{{- if or (has $name $managed) (and $.Values.litellm.enabled (has $name (list "LITELLM_BASE_URL" "LITELLM_API_KEY" "LITELLM_MASTER_KEY" "GRADELLM_AGENT_MODEL"))) }}
{{- fail (printf "config.extraEnv sets %s, which this chart already sets from its own values. Change the value that owns it instead." $name) }}
{{- end }}
{{- if has $name (values $.Values.secretKeys) }}
{{- fail (printf "config.extraEnv sets %s, which comes from the %s secret. Put it in the secret, not in values - an env entry here would sit in plain text in the release." $name $.Values.existingSecret) }}
{{- end }}
- name: {{ $name }}
  value: {{ $value | quote }}
{{- end }}
{{- range $name, $key := .Values.secretKeys }}
{{- if and $.Values.mail.host (has $key (list "DJANGO_EMAIL_HOST_PASSWORD" "DJANGO_EMAIL_HOST_USER")) }}
{{- fail (printf "Remove %s from secretKeys when using mail.existingSecret" $key) }}
{{- end }}
{{- if or (eq $key "KUBECONFIG") (hasPrefix "GRADELLM_KUBERNETES_" $key) (hasPrefix "GRADELLM_OPENSANDBOX_" $key) }}
{{- fail (printf "%s belongs in worker-only sandbox settings, not secretKeys" $key) }}
{{- end }}
{{- if and $.Values.litellm.enabled (eq $key "OPENROUTER_API_KEY") }}{{ continue }}{{ end }}
- name: {{ $key }}
  valueFrom:
    secretKeyRef:
      name: {{ $.Values.existingSecret }}
      key: {{ $key }}
      optional: {{ not (has $key (list "DATABASE_URL" "REDIS_URL" "CELERY_BROKER_URL" "DJANGO_SECRET_KEY")) }}
{{- end }}
{{- end -}}

{{- define "gradellm.scratchVolumes" -}}
{{- with .Values.speechModelClaim }}
- name: speech-models
  persistentVolumeClaim: {claimName: {{ . | quote }}, readOnly: true}
{{- end }}
- name: tmp
  emptyDir: {}
- name: run
  emptyDir: {}
{{- if .Values.observability.metrics.enabled }}
- name: metrics
  emptyDir: {}
{{- end }}
{{- end -}}

{{- define "gradellm.scratchMounts" -}}
{{- with .Values.speechModelClaim }}
- {name: speech-models, mountPath: /opt/vosk-models, readOnly: true}
{{- end }}
- name: tmp
  mountPath: /tmp
- name: run
  mountPath: /var/run/gradellm
{{- if .Values.observability.metrics.enabled }}
- {name: metrics, mountPath: /var/run/gradellm/metrics}
{{- end }}
{{- end -}}

{{- define "gradellm.podSpread" -}}
{{- if .Values.topologySpreadConstraints.enabled }}
topologySpreadConstraints:
  {{- range $key := list "topology.kubernetes.io/zone" "kubernetes.io/hostname" }}
  - maxSkew: {{ $.Values.topologySpreadConstraints.maxSkew }}
    topologyKey: {{ $key }}
    whenUnsatisfiable: ScheduleAnyway
    labelSelector:
      matchLabels:
        {{- include "gradellm.selectorLabels" $ | nindent 8 }}
        app.kubernetes.io/component: {{ $.component }}
        {{- with $.pool }}
        gradellm.io/pool: {{ . }}
        {{- end }}
  {{- end }}
{{- end }}
{{- end -}}
