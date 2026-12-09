{{- /* Single source: abba/chart/_abba.tpl (copied into the four charts by scripts/sync-abba-addon.py). Which workflow engine the app is wired to: the ABBA one, the payment-workflow gateway, or none. */ -}}
{{- /* The read-only API token the workflow pods use on /api/query (a sql_reader token, Server#313): omnigate.sqlReaderApiToken, or one derived from omnigate.adminApiToken.
     Empty when neither is set. secrets.yaml registers it with the app; the ABBA and payment-workflow pods get it instead of the admin token. */ -}}
{{- define "omnigate.sqlReaderApiToken" -}}
{{- if .Values.omnigate.sqlReaderApiToken }}{{ .Values.omnigate.sqlReaderApiToken }}{{ else if .Values.omnigate.adminApiToken }}{{ printf "sql-reader:%s:%s" (include "omnigate.fullname" .) .Values.omnigate.adminApiToken | sha256sum }}{{ end -}}
{{- end -}}
{{- define "omnigate.abbaWorkflows" -}}{{- if and .Values.abba.enabled .Values.abba.workflows.enabled }}true{{ end -}}{{- end -}}
{{- define "omnigate.engineName" -}}{{- if include "omnigate.abbaWorkflows" . }}abba-agents{{ else if and .Values.paymentWorkflow.enabled .Values.paymentWorkflow.gateway.enabled }}payment-workflow{{ end -}}{{- end -}}
{{- define "omnigate.engineManifest" -}}{{ include "omnigate.fullname" . }}{{ if include "omnigate.abbaWorkflows" . }}-abba-agents-manifest{{ else }}-workflow-manifest{{ end }}{{- end -}}
