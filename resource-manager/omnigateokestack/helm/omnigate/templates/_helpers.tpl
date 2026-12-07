{{- define "omnigate.fullname" -}}
{{- .Release.Name -}}
{{- end -}}

{{- define "omnigate.postgresHost" -}}
{{- printf "%s-postgres" (include "omnigate.fullname" .) -}}
{{- end -}}

{{- /* HTTPS modes: "custom" when a keystore is supplied, "auto" (a self-signed certificate made at first start) when HTTPS is on without one. */ -}}
{{- define "omnigate.tlsCustom" -}}{{- if and .Values.tls.enabled .Values.tls.keystore }}true{{ end -}}{{- end -}}
{{- define "omnigate.tlsAuto" -}}{{- if and .Values.tls.enabled (not .Values.tls.keystore) }}true{{ end -}}{{- end -}}
{{- define "omnigate.tlsDir" -}}{{- if .Values.omnigate.configDb.external }}/etc/omnigate-tls{{ else }}/var/lib/omnigate/data/tls{{ end -}}{{- end -}}

{{- define "omnigate.labels" -}}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/part-of: omnigate
{{- end -}}

{{- /*
Shared pod template (metadata + spec) for the omnigate container -- used by both the default
Deployment and the clusterEnabled StatefulSet in omnigate.yaml, so the two workload kinds don't
duplicate the whole container/env/volume spec. Call as
{{ include "omnigate.podTemplate" . | nindent 4 }} directly under a `template:` key.
*/ -}}
{{- define "omnigate.podTemplate" -}}
metadata:
  labels:
    app.kubernetes.io/instance: {{ .Release.Name }}
    app.kubernetes.io/component: omnigate
  annotations:
    # See the Deployment's own historical comment (still applies): envFrom vars are read once at
    # container start, so these checksums are what actually triggers a rollout when the rendered
    # Secret/ConfigMap content changes -- e.g. a `terraform apply` that only changes
    # omnigate_llm_api_key or image.tag.
    checksum/secret: {{ include (print .Template.BasePath "/secrets.yaml") . | sha256sum }}
{{- if include "omnigate.tlsCustom" . }}
    # The keystore is read once at startup, so a new certificate must roll the pods.
    checksum/tls: {{ include (print .Template.BasePath "/tls.yaml") . | sha256sum }}
{{- end }}
    checksum/configmap: {{ include (print .Template.BasePath "/configmap.yaml") . | sha256sum }}
spec:
  serviceAccountName: {{ include "omnigate.fullname" . }}-omnigate
  # The image runs as uid 10001 (since 0.10.11) and a cloud volume is owned by root, so without fsGroup the pod could not write
  # /var/lib/omnigate/data and the app would stop at startup. Kubernetes gives the volume this group (and group write), including a
  # volume an earlier release created as root, so an upgrade needs no manual chown. OnRootMismatch skips the recursive change on
  # a large volume that is already right.
  securityContext:
    fsGroup: 10001
    fsGroupChangePolicy: OnRootMismatch
{{- if gt (int .Values.omnigate.replicaCount) 1 }}
  # More than one replica: prefer to put them on different nodes, so one node going down (or being drained for maintenance) does not take every
  # replica with it. "Preferred", not "required": with fewer nodes than replicas the extra replicas still start (on a shared node) instead of
  # sitting Pending. Together with the PodDisruptionBudget (pdb.yaml) this is what keeps the app up through a node drain.
  affinity:
    podAntiAffinity:
      preferredDuringSchedulingIgnoredDuringExecution:
        - weight: 100
          podAffinityTerm:
            topologyKey: kubernetes.io/hostname
            labelSelector:
              matchLabels:
                app.kubernetes.io/instance: {{ .Release.Name }}
                app.kubernetes.io/component: omnigate
{{- end }}
{{- if and .Values.image.pullUsername .Values.image.pullAuthToken }}
  imagePullSecrets:
    - name: {{ include "omnigate.fullname" . }}-omnigate-imagepull
{{- end }}
  initContainers:
{{- if include "omnigate.tlsAuto" . }}
    # No certificate supplied: make a self-signed one for the load balancer's address, the first time (kept on the data volume, so it survives
    # restarts; made again if the address changes). The app rejects an HTTPS request whose Host is not named in the certificate ("Invalid SNI"), so the
    # address has to be in it: the first step reads it from the Service, the second makes the certificate with the image's own keytool. Browsers
    # show a "not trusted" warning for it until you supply your own certificate (tls.keystore).
    - name: tls-address
      image: docker.io/library/python:3.12-slim
      command:
        - python
        - -c
        - |
          import json, os, ssl, time, urllib.request
          b = "/var/run/secrets/kubernetes.io/serviceaccount/"
          tok = open(b + "token").read(); ns = open(b + "namespace").read()
          ctx = ssl.create_default_context(cafile=b + "ca.crt")
          url = "https://%s:%s/api/v1/namespaces/%s/services/{{ include "omnigate.fullname" . }}-omnigate-http" % (os.environ["KUBERNETES_SERVICE_HOST"], os.environ["KUBERNETES_SERVICE_PORT"], ns)
          addrs = []
          for _ in range(180):
              try:
                  req = urllib.request.Request(url, headers={"Authorization": "Bearer " + tok})
                  ing = json.load(urllib.request.urlopen(req, context=ctx, timeout=10)).get("status", {}).get("loadBalancer", {}).get("ingress", [])
                  addrs = sorted(x.get("ip") or x.get("hostname") for x in ing if x.get("ip") or x.get("hostname"))
              except Exception as e:
                  print("waiting for the load balancer address:", e)
              if addrs:
                  break
              time.sleep(5)
          open("/work/address", "w").write(" ".join(addrs))
          print("load balancer address(es):", addrs or "none yet; the certificate will not name one")
      volumeMounts:
        - name: tls-work
          mountPath: /work
    - name: tls-init
      image: "{{ .Values.image.repository }}:{{ .Values.image.tag }}"
      imagePullPolicy: {{ .Values.image.pullPolicy }}
      command:
        - sh
        - -c
        - |
          D={{ include "omnigate.tlsDir" . }}
          mkdir -p $D
          A=$(cat /work/address 2>/dev/null || true)
          if [ -s $D/omnigate.p12 ] && [ "$(cat $D/address 2>/dev/null)" = "$A" ]; then exit 0; fi
          rm -f $D/omnigate.p12
          SAN="dns:omnigate,dns:localhost"
          for a in $A; do case "$a" in *[a-zA-Z]*) SAN="$SAN,dns:$a";; *) SAN="$SAN,ip:$a";; esac; done
          keytool -genkeypair -alias omnigate -keyalg RSA -keysize 2048 -validity 3650 -storetype PKCS12 -keystore $D/omnigate.p12 \
            -storepass omnigate-selfsigned -keypass omnigate-selfsigned -dname "CN=omnigate" -ext "san=$SAN"
          printf '%s' "$A" > $D/address
      volumeMounts:
        - name: tls-work
          mountPath: /work
{{- if .Values.omnigate.configDb.external }}
        - name: tls
          mountPath: /etc/omnigate-tls
{{- else }}
        - name: data
          mountPath: /var/lib/omnigate/data
{{- end }}
{{- end }}
    - name: wait-for-postgres
      image: docker.io/library/postgres:16-alpine
      command:
        - sh
        - -c
        - until pg_isready -h {{ include "omnigate.postgresHost" . }} -U {{ .Values.postgres.user }}; do sleep 2; done
{{- if .Values.tpch.enabled }}
    # The TPC-H backends are registered at startup, so the pod must not start until the loader has
    # finished. `orders` is loaded last, so a full-size orders table means everything is in place.
    - name: wait-for-tpch
      image: docker.io/library/postgres:16-alpine
      env:
        - name: PGPASSWORD
          valueFrom:
            secretKeyRef:
              name: {{ include "omnigate.fullname" . }}-postgres-secret
              key: POSTGRES_PASSWORD
      command:
        - sh
        - -c
        - >-
          until [ "$(psql -h {{ include "omnigate.postgresHost" . }} -U {{ .Values.postgres.user }} -d {{ .Values.tpch.database }} -tAc 'SELECT count(*) FROM orders' 2>/dev/null || echo 0)" -ge {{ int (mulf 1500000 .Values.tpch.scaleFactor) }} ]; do sleep 5; done
{{- end }}
{{- if include "omnigate.hasMariadb" . }}
{{- include "omnigate.mariadbWaitInit" . | nindent 4 }}
{{- end }}
{{- if include "omnigate.manufacturing" . }}
{{- include "omnigate.manufacturingDemoInit" . | nindent 4 }}
{{- end }}
{{- if include "omnigate.hasSmithsonian" . }}
{{- include "omnigate.packsWaitInit" . | nindent 4 }}
{{- else if include "omnigate.embedding" . }}
{{- include "omnigate.embedWaitInit" . | nindent 4 }}
{{- end }}
{{- include "omnigate.readOnlyRoleInit" . | nindent 4 }}
  containers:
    - name: omnigate
      image: "{{ .Values.image.repository }}:{{ .Values.image.tag }}"
      imagePullPolicy: {{ .Values.image.pullPolicy }}
      # Least privilege for the app container only (the init containers, such as the database one, have their own needs): the image runs as 10001 since
      # 0.10.11, so say so, and drop everything it does not need. The root filesystem is read-only; the JVM and DuckDB write under /tmp, which is a scratch volume.
      securityContext:
        runAsNonRoot: true
        runAsUser: 10001
        runAsGroup: 10001
        allowPrivilegeEscalation: false
        readOnlyRootFilesystem: true
        capabilities:
          drop: ["ALL"]
        seccompProfile:
          type: RuntimeDefault
      envFrom:
        - configMapRef:
            name: {{ include "omnigate.fullname" . }}-omnigate-config
        - secretRef:
            name: {{ include "omnigate.fullname" . }}-omnigate-secret
      env:
        # The app's strict security profile (app versions after 0.10.11; ignored by older ones): deny unlisted tables and verify columns when a
        # policy is set, enforce the content security policy, and never run without sign-in.
        - name: OMNIGATE_SECURITY_PROFILE
          value: strict
        # DuckDB, which runs cross-source joins, spills past its memory limit to a volume of its own with a size limit (Docker#320), so
        # a big join cannot fill the node's disk; one statement may use at most duckdbSpill.maxPerStatement of it.
        - name: OMNIGATE_DUCKDB_TEMP_DIRECTORY
          value: /var/cache/omnigate-duckdb
        - name: OMNIGATE_DUCKDB_MAX_TEMP_SIZE
          value: {{ .Values.duckdbSpill.maxPerStatement | quote }}
        # Encrypts the app's stored settings at rest (source passwords, tokens, the model key); the key lives in its own Secret, see secrets.yaml.
{{- if .Values.configEncryption.enabled }}
        - name: OMNIGATE_CONFIG_ENCRYPTION_KEY
          valueFrom:
            secretKeyRef:
              name: {{ include "omnigate.fullname" . }}-config-key
              key: OMNIGATE_CONFIG_ENCRYPTION_KEY
{{- end }}
{{- if include "omnigate.tlsCustom" . }}
        # A certificate the operator supplied is one browsers trust, so HSTS is safe to turn on (six months). With the self-signed default it is not.
        - name: OMNIGATE_HSTS_MAX_AGE_SECONDS
          value: "15552000"
{{- end }}
        # The signed licence that lets the free image run as the commercial edition (thinkingsense-ai/Server#18). The app
        # re-reads this file every minute, so a renewed licence applies without a restart. It is a whole-directory Secret
        # mount (not subPath, which never updates) and the Secret is its own template (license.yaml), outside the checksum
        # annotation above, so changing it does not roll the pods.
        - name: OMNIGATE_LICENSE_FILE
          value: /etc/omnigate-license/license
{{- if include "omnigate.engineName" . }}
        - name: OMNIGATE_WORKFLOW_ENGINE
          value: "http://{{ include "omnigate.fullname" . }}-{{ include "omnigate.engineName" . }}:8094"
        - name: OMNIGATE_WORKFLOW_ENGINE_TOKEN
          valueFrom:
            secretKeyRef:
              name: {{ include "omnigate.fullname" . }}-{{ include "omnigate.engineName" . }}
              key: GATEWAY_TOKEN
        - name: OMNIGATE_WORKFLOW_MANIFEST
          value: /etc/omnigate-workflows/workflows.json
{{- end }}
{{- if include "omnigate.tlsCustom" . }}
        - name: OMNIGATE_TLS_KEYSTORE
          value: /etc/omnigate-tls/omnigate.p12
        - name: OMNIGATE_TLS_KEYSTORE_PASSWORD
          valueFrom:
            secretKeyRef:
              name: {{ include "omnigate.fullname" . }}-omnigate-tls
              key: password
{{- else if include "omnigate.tlsAuto" . }}
        - name: OMNIGATE_TLS_KEYSTORE
          value: {{ include "omnigate.tlsDir" . }}/omnigate.p12
        - name: OMNIGATE_TLS_KEYSTORE_PASSWORD
          value: omnigate-selfsigned
{{- end }}
      ports:
        - name: http
          containerPort: 8080
{{- if .Values.tls.enabled }}
        - name: https
          containerPort: 8443
{{- end }}
        - name: oracle-wire
          containerPort: 1521
        - name: pg-wire
          containerPort: 5433
        - name: mysql-wire
          containerPort: 3306
        - name: grpc
          containerPort: 7070
{{- if .Values.omnigate.clusterEnabled }}
        - name: ignite-disco
          containerPort: 47500
        - name: ignite-comm
          containerPort: 47100
{{- end }}
      volumeMounts:
        - name: license
          mountPath: /etc/omnigate-license
          readOnly: true
{{- if include "omnigate.engineName" . }}
        - name: workflows
          mountPath: /etc/omnigate-workflows
          readOnly: true
{{- end }}
{{- if include "omnigate.tlsCustom" . }}
        - name: tls
          mountPath: /etc/omnigate-tls
          readOnly: true
{{- else if and (include "omnigate.tlsAuto" .) .Values.omnigate.configDb.external }}
        - name: tls
          mountPath: /etc/omnigate-tls
          readOnly: true
{{- end }}
{{- if not .Values.omnigate.configDb.external }}
        - name: data
          mountPath: /var/lib/omnigate/data
        - name: tmp
          mountPath: /tmp
{{- end }}
        - name: duckdb-spill
          mountPath: /var/cache/omnigate-duckdb
      readinessProbe:
        httpGet:
          path: /
          port: 8080
        initialDelaySeconds: 15
        periodSeconds: 10
      resources:
        {{- toYaml .Values.resources.omnigate | nindent 8 }}
  volumes:
    - name: license
      secret:
        secretName: {{ include "omnigate.fullname" . }}-omnigate-license
        optional: true
{{- if include "omnigate.engineName" . }}
    - name: workflows
      configMap:
        name: {{ include "omnigate.engineManifest" . }}
{{- end }}
{{- if include "omnigate.tlsCustom" . }}
    - name: tls
      secret:
        secretName: {{ include "omnigate.fullname" . }}-omnigate-tls
{{- else if and (include "omnigate.tlsAuto" .) .Values.omnigate.configDb.external }}
    - name: tls
      emptyDir: {}
{{- end }}
{{- if include "omnigate.tlsAuto" . }}
    - name: tls-work
      emptyDir: {}
{{- end }}
{{- if not .Values.omnigate.configDb.external }}
    - name: data
      persistentVolumeClaim:
        claimName: {{ include "omnigate.fullname" . }}-omnigate-data
    - name: tmp
      emptyDir: {}
{{- end }}
    - name: duckdb-spill
      emptyDir:
        sizeLimit: {{ .Values.duckdbSpill.sizeLimit }}
{{- end -}}

{{- /*
Init container that makes sure the app's SELECT-only database account exists and has exactly SELECT on everything in the demo
database. Runs as the postgres superuser, on every pod start, so it works for a fresh stack (the database was just seeded) and
for one upgraded from a release that connected as the superuser (the data is already there). Idempotent; retried because two
replicas starting together can race on ALTER ROLE.
*/ -}}
{{- define "omnigate.readOnlyRoleInit" -}}
- name: ensure-readonly-role
  image: docker.io/library/postgres:16-alpine
  env:
    - name: PGHOST
      value: {{ include "omnigate.postgresHost" . | quote }}
    - name: PGDATABASE
      value: {{ .Values.postgres.database | quote }}
    - name: PGUSER
      valueFrom:
        secretKeyRef:
          name: {{ include "omnigate.fullname" . }}-postgres-secret
          key: POSTGRES_USER
    - name: PGPASSWORD
      valueFrom:
        secretKeyRef:
          name: {{ include "omnigate.fullname" . }}-postgres-secret
          key: POSTGRES_PASSWORD
    - name: RO_USER
      valueFrom:
        secretKeyRef:
          name: {{ include "omnigate.fullname" . }}-postgres-ro-secret
          key: PG_RO_USER
    - name: RO_PASSWORD
      valueFrom:
        secretKeyRef:
          name: {{ include "omnigate.fullname" . }}-postgres-ro-secret
          key: PG_RO_PASSWORD
  command:
    - sh
    - -c
    - |
      set -e
      cat > /tmp/readonly-role.sql <<'SQL'
      SELECT format('CREATE ROLE %I LOGIN', :'ro') WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'ro') \gexec
      SELECT format('ALTER ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD %L', :'ro', :'pw') \gexec
      SELECT format('ALTER ROLE %I SET default_transaction_read_only = on', :'ro') \gexec
      SELECT format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), :'ro') \gexec
      SELECT format('GRANT USAGE ON SCHEMA %I TO %I', nspname, :'ro') FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname <> 'information_schema' \gexec
      SELECT format('GRANT SELECT ON ALL TABLES IN SCHEMA %I TO %I', nspname, :'ro') FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname <> 'information_schema' \gexec
      SELECT format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I GRANT SELECT ON TABLES TO %I', nspname, :'ro') FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname <> 'information_schema' \gexec
      SQL
      until pg_isready; do sleep 2; done
      until psql -v ON_ERROR_STOP=1 -v ro="$RO_USER" -v pw="$RO_PASSWORD" -f /tmp/readonly-role.sql; do echo "retrying"; sleep 3; done
{{- end -}}

{{- /*
Adds the parts / bill of materials / supplier capability / quote tables to the three demo schemas (files/seed-manufacturing.sql).
Not part of the one-time Postgres seed, because that only runs on an empty data volume and a stack upgraded in place would never get
it (and would be offered trusted questions about tables that do not exist). Runs before ensure-readonly-role so its grants cover them.
*/ -}}
{{- define "omnigate.manufacturingDemoInit" -}}
- name: ensure-manufacturing-demo
  image: docker.io/library/postgres:16-alpine
  env:
    - name: PGHOST
      value: {{ include "omnigate.postgresHost" . | quote }}
    - name: PGDATABASE
      value: {{ .Values.postgres.database | quote }}
    - name: PGUSER
      valueFrom:
        secretKeyRef:
          name: {{ include "omnigate.fullname" . }}-postgres-secret
          key: POSTGRES_USER
    - name: PGPASSWORD
      valueFrom:
        secretKeyRef:
          name: {{ include "omnigate.fullname" . }}-postgres-secret
          key: POSTGRES_PASSWORD
    - name: MFG_SQL
      valueFrom:
        configMapKeyRef:
          name: {{ include "omnigate.fullname" . }}-seed-manufacturing
          key: seed-manufacturing.sql
  command:
    - sh
    - -c
    - |
      set -e
      until pg_isready; do sleep 2; done
      # Only when the tables are not there yet and the three demo schemas are (a database that was replaced is left alone).
      todo=$(psql -tAc "SELECT to_regclass('inventory.parts') IS NULL AND to_regclass('suppliers.suppliers') IS NOT NULL AND to_regclass('inventory.warehouse_inventory') IS NOT NULL AND to_regclass('procurement.purchase_orders') IS NOT NULL")
      if [ "$todo" = t ]; then
        until printf '%s\n' "$MFG_SQL" | psql -v ON_ERROR_STOP=1 -1 -f -; do echo "retrying"; sleep 3; done
      fi
{{- end -}}

{{- define "omnigate.mariadbHost" -}}
{{- printf "%s-mariadb" (include "omnigate.fullname" .) -}}
{{- end -}}

{{- /*
Waits for the MariaDB half of the IT & operational risk pack. The app registers its data sources at startup, so it must not start before
the database accepts connections. `mariadb-admin ping` exits 0 whenever the server answers, even if it refuses the login, and a server
still running its first-time setup only listens on a local socket, so a TCP answer means the real server is up. `--skip-ssl`
is needed: the 11.x client checks the server's certificate by default and the image's is self-signed, so without it the
command exits 1 and this container waits forever (found in the first live deploy).
*/ -}}
{{- define "omnigate.mariadbWaitInit" -}}
- name: wait-for-mariadb
  image: {{ .Values.mariadb.image }}
  command:
    - sh
    - -c
    - until mariadb-admin ping -h {{ include "omnigate.mariadbHost" . }} --silent --skip-ssl; do sleep 2; done
{{- end -}}

{{- /* The all-packs demo set: every demo pack at once (supply chain, manufacturing, IT & operational risk, Smithsonian). */ -}}
{{- define "omnigate.packs" -}}{{- if or (eq (include "omnigate.dataset" .) "all-packs") (eq (include "omnigate.dataset" .) "mix") }}true{{ end -}}{{- end -}}
{{- /* The MariaDB database (`security`) is part of the IT & operational risk pack, on its own or inside all-packs. */ -}}
{{- define "omnigate.hasMariadb" -}}{{- if or (eq (include "omnigate.dataset" .) "it-risk") (eq (include "omnigate.dataset" .) "treasury") (eq (include "omnigate.dataset" .) "all-packs") (and (eq (include "omnigate.dataset" .) "mix") (or (include "omnigate.has" (dict "ctx" . "pack" "it-risk")) (include "omnigate.has" (dict "ctx" . "pack" "treasury")))) }}true{{ end -}}{{- end -}}
{{- define "omnigate.embedHost" -}}
{{- printf "%s-packs-embed" (include "omnigate.fullname" .) -}}
{{- end -}}
{{- define "omnigate.s3Host" -}}
{{- printf "%s-packs-s3" (include "omnigate.fullname" .) -}}
{{- end -}}

{{- /*
Waits for the all-packs demo's two loads: the Smithsonian table in Postgres (created in one transaction by the packs-loader Job, so its
existence means every row is in) and the museum directory in the object store. The app registers its data sources at startup, so it
must not start before both are there. Runs before ensure-readonly-role so that role's SELECT grants cover the smithsonian schema.
*/ -}}
{{- define "omnigate.packsWaitInit" -}}
- name: wait-for-packs-data
  image: docker.io/library/postgres:16-alpine
  env:
    - name: PGHOST
      value: {{ include "omnigate.postgresHost" . | quote }}
    - name: PGDATABASE
      value: {{ .Values.postgres.database | quote }}
    - name: PGUSER
      valueFrom:
        secretKeyRef:
          name: {{ include "omnigate.fullname" . }}-postgres-secret
          key: POSTGRES_USER
    - name: PGPASSWORD
      valueFrom:
        secretKeyRef:
          name: {{ include "omnigate.fullname" . }}-postgres-secret
          key: POSTGRES_PASSWORD
  command:
    - sh
    - -c
    - |
      until [ "$(psql -tAc "SELECT to_regclass('smithsonian.si_topics') IS NOT NULL" 2>/dev/null)" = t ]; do echo "waiting for the Smithsonian table"; sleep 3; done
      until wget -q -O /dev/null http://{{ include "omnigate.s3Host" . }}:9000/{{ .Values.packs.bucket }}/museums.csv; do echo "waiting for the museum directory"; sleep 3; done
      until wget -q -O /dev/null http://{{ include "omnigate.embedHost" . }}:8090/health; do echo "waiting for the embedding model"; sleep 3; done
{{- end -}}

{{- /* Standalone demo sets that replace the supply-chain data: it-risk, bom (BOM / sourcing), treasury (cash, payables, hedges, debt). */ -}}
{{- define "omnigate.standalone" -}}{{- if or (eq (include "omnigate.dataset" .) "it-risk") (eq (include "omnigate.dataset" .) "bom") (eq (include "omnigate.dataset" .) "treasury") }}true{{ end -}}{{- end -}}
{{- /* The MariaDB database the app reads: `erp` for the treasury pack, `security` for the IT & operational risk pack. */ -}}
{{- define "omnigate.mariadbDatabase" -}}{{ ternary "erp" "security" (eq (include "omnigate.erpOnly" .) "true") }}{{- end -}}
{{- define "omnigate.mariadbSeedName" -}}{{ ternary "seed-treasury-mariadb" "seed-it-risk-mariadb" (eq (include "omnigate.erpOnly" .) "true") }}{{- end -}}
{{- define "omnigate.postgresSeedName" -}}{{- if include "omnigate.packs" . }}seed-packs-postgres{{ else if eq (include "omnigate.dataset" .) "it-risk" }}seed-it-risk-postgres{{ else if eq (include "omnigate.dataset" .) "bom" }}seed-bom-postgres{{ else if eq (include "omnigate.dataset" .) "treasury" }}seed-treasury-postgres{{ else }}seed-supply-chain{{ end -}}{{- end -}}

{{- /* The embedding model Deployment and question matching (approved questions served from their saved SQL): all-packs, and the bom and treasury sets. */ -}}
{{- define "omnigate.embedding" -}}{{- if or (eq (include "omnigate.dataset" .) "all-packs") (eq (include "omnigate.dataset" .) "bom") (eq (include "omnigate.dataset" .) "treasury") (and (eq (include "omnigate.dataset" .) "mix") (or (include "omnigate.has" (dict "ctx" . "pack" "bom")) (include "omnigate.has" (dict "ctx" . "pack" "treasury")) (include "omnigate.has" (dict "ctx" . "pack" "abba-it-risk")))) }}true{{ end -}}{{- end -}}
{{- /* Waits for the embedding model to answer before the app starts (the bom and treasury sets; all-packs has this inside packsWaitInit). */ -}}
{{- define "omnigate.embedWaitInit" -}}
- name: wait-for-embedding-model
  image: docker.io/library/postgres:16-alpine
  command:
    - sh
    - -c
    - until wget -q -O /dev/null http://{{ include "omnigate.embedHost" . }}:8090/health; do echo "waiting for the embedding model"; sleep 3; done
{{- end -}}

{{- /*
Pack selection (phase 6). `demoDatasets` is a list of packs; when it is empty the single `demoDataset` string rules, exactly as before. A selection is checked, put in a
fixed order, and mapped back onto the five configurations the charts always had where it equals one: `omnigate.dataset` answers supply-chain, it-risk, bom, treasury or
all-packs for those, and "mix" for any other combination, which is deployed the all-packs way (one connector per kind, schemas discovered) holding only the chosen packs.
*/ -}}
{{- define "omnigate.selection" -}}
{{- if .Values.demoDatasets -}}
{{- $known := list "supply-chain" "manufacturing" "it-risk" "smithsonian" "bom" "treasury" "abba-it-risk" -}}
{{- $sel := list -}}
{{- range .Values.demoDatasets -}}
{{- if not (has . $known) -}}{{- fail (printf "demoDatasets: %q is not a pack the charts can deploy (known: %s)" . (join ", " $known)) -}}{{- end -}}
{{- $sel = append $sel . -}}
{{- end -}}
{{- if and (has "manufacturing" $sel) (not (has "supply-chain" $sel)) -}}{{- $sel = append $sel "supply-chain" -}}{{- end -}}
{{- /* abba-it-risk (the ABBA IT-risk investigation data: schemas rca, estate, register) reads beside the IT and operational risk pack, so it brings that pack in. */ -}}
{{- if and (has "abba-it-risk" $sel) (not (has "it-risk" $sel)) -}}{{- $sel = append $sel "it-risk" -}}{{- end -}}
{{- $out := list -}}
{{- range $known -}}{{- if has . $sel -}}{{- $out = append $out . -}}{{- end -}}{{- end -}}
{{- if and (has "smithsonian" $out) (ne (len (without $out "abba-it-risk")) 6) -}}{{- fail "demoDatasets: the Smithsonian pack (object store, loader, vocabulary) is only deployed together with all six packs for now; leave it out of a smaller selection or select every pack" -}}{{- end -}}
{{- toJson $out -}}
{{- end -}}
{{- end -}}

{{- define "omnigate.dataset" -}}
{{- $sel := include "omnigate.selection" . -}}
{{- if not $sel -}}{{ .Values.demoDataset }}
{{- else -}}
{{- $l := $sel | fromJsonArray -}}
{{- if and (eq (len $l) 6) (not (has "abba-it-risk" $l)) -}}all-packs
{{- else if and (eq (len $l) 1) (has (first $l) (list "supply-chain" "it-risk" "bom" "treasury")) -}}{{ first $l }}
{{- else if and (has "supply-chain" $l) (le (len $l) 2) (not (has "it-risk" $l)) (not (has "bom" $l)) (not (has "treasury" $l)) -}}supply-chain
{{- else -}}mix
{{- end -}}
{{- end -}}
{{- end -}}

{{- /* Is this pack part of the deployment? Called as (include "omnigate.has" (dict "ctx" . "pack" "bom")). Prints "true" or nothing. */ -}}
{{- define "omnigate.has" -}}
{{- $sel := include "omnigate.selection" .ctx -}}
{{- if $sel -}}{{- if has .pack ($sel | fromJsonArray) -}}true{{- end -}}
{{- else if and (eq .ctx.Values.demoDataset "all-packs") (ne .pack "abba-it-risk") -}}true
{{- else if eq .ctx.Values.demoDataset .pack -}}true
{{- end -}}
{{- end -}}

{{- /* Manufacturing tables and questions: with a selection, whether manufacturing is in it; without one, the old `manufacturingDemo.enabled` on the data sets that are not standalone. */ -}}
{{- define "omnigate.manufacturing" -}}
{{- if include "omnigate.selection" . -}}{{ include "omnigate.has" (dict "ctx" . "pack" "manufacturing") }}
{{- else if and .Values.manufacturingDemo.enabled (not (include "omnigate.standalone" .)) -}}true
{{- end -}}
{{- end -}}

{{- /* The object store, loader and Smithsonian vocabulary: all-packs only for now. */ -}}
{{- define "omnigate.hasSmithsonian" -}}{{- if and (include "omnigate.packs" .) (include "omnigate.has" (dict "ctx" . "pack" "smithsonian")) }}true{{ end -}}{{- end -}}

{{- /* The Treasury pack without the IT & risk pack: the MariaDB holds only `erp`. */ -}}
{{- define "omnigate.erpOnly" -}}{{- if or (eq (include "omnigate.dataset" .) "treasury") (and (eq (include "omnigate.dataset" .) "mix") (include "omnigate.has" (dict "ctx" . "pack" "treasury")) (not (include "omnigate.has" (dict "ctx" . "pack" "it-risk")))) }}true{{ end -}}{{- end -}}

{{- /* The schemas the federation planner may discover, in the order the all-packs set always listed them. */ -}}
{{- define "omnigate.federationSchemas" -}}
{{- $out := list -}}
{{- range $p := list (list "suppliers" "supply-chain") (list "inventory" "supply-chain") (list "procurement" "supply-chain") (list "risk" "it-risk") (list "smithsonian" "smithsonian") (list "security" "it-risk") (list "museums" "smithsonian") (list "bom" "bom") (list "treasury" "treasury") (list "erp" "treasury") (list "rca" "abba-it-risk") (list "estate" "abba-it-risk") (list "register" "abba-it-risk") -}}
{{- if include "omnigate.has" (dict "ctx" $ "pack" (index $p 1)) -}}{{- $out = append $out (index $p 0) -}}{{- end -}}
{{- end -}}
{{- join "," $out -}}
{{- end -}}
