{{- /* Single source: abba/chart/_abba.tpl (copied into the four charts by scripts/sync-abba-addon.py). Which workflow engine the app is wired to: the ABBA one, the payment-workflow gateway, or none. */ -}}
{{- define "omnigate.abbaWorkflows" -}}{{- if and .Values.abba.enabled .Values.abba.workflows.enabled }}true{{ end -}}{{- end -}}
{{- define "omnigate.engineName" -}}{{- if include "omnigate.abbaWorkflows" . }}abba-agents{{ else if and .Values.paymentWorkflow.enabled .Values.paymentWorkflow.gateway.enabled }}payment-workflow{{ end -}}{{- end -}}
{{- define "omnigate.engineManifest" -}}{{ include "omnigate.fullname" . }}{{ if include "omnigate.abbaWorkflows" . }}-abba-agents-manifest{{ else }}-workflow-manifest{{ end }}{{- end -}}
