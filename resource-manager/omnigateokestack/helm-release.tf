# Both providers authenticate against the cluster this same apply just created, using the OCI
# CLI's own token-generating exec plugin (the standard pattern for OKE + Terraform's
# kubernetes/helm providers -- Resource Manager's runner ships the OCI CLI precisely so this
# works without a separately-managed kubeconfig or long-lived cluster credential). Verify this
# resolves cleanly on a real `terraform plan` in Resource Manager (Phase E) -- it's the one piece
# of this stack that depends on tooling inside ORM's execution environment rather than the OCI
# Terraform provider alone.
locals {
  kube_config    = yamldecode(data.oci_containerengine_cluster_kube_config.this.content)
  cluster_server = local.kube_config.clusters[0].cluster.server
  cluster_ca     = local.kube_config.clusters[0].cluster["certificate-authority-data"]
}

provider "kubernetes" {
  host                   = local.cluster_server
  cluster_ca_certificate = base64decode(local.cluster_ca)
  exec {
    api_version = "client.authentication.k8s.io/v1beta1"
    command     = "oci"
    args        = ["ce", "cluster", "generate-token", "--cluster-id", oci_containerengine_cluster.this.id, "--region", var.region]
  }
}

provider "helm" {
  kubernetes {
    host                   = local.cluster_server
    cluster_ca_certificate = base64decode(local.cluster_ca)
    exec {
      api_version = "client.authentication.k8s.io/v1beta1"
      command     = "oci"
      args        = ["ce", "cluster", "generate-token", "--cluster-id", oci_containerengine_cluster.this.id, "--region", var.region]
    }
  }
}

# Deletes stray PVCs before the cluster is torn down, so their backing block volumes actually
# get reclaimed instead of orphaned. `helm uninstall` deletes the StatefulSet but deliberately
# leaves its volumeClaimTemplates-created PVCs behind (standard Kubernetes data-safety behavior)
# -- left alone that's permanent, since once `terraform destroy` reaches the cluster/node pool
# next, the CSI driver is gone too and nothing ever processes the PVC's deletion. Confirmed live:
# seven abandoned 50GB block volumes (350GB) from past test destroys, silently exceeding the
# tenancy's 200GB Always Free block-storage cap and blocking every later deploy's own volume
# provisioning until manually cleaned up.
#
# `depends_on` here is load-bearing for ordering, not just "needs the node pool to exist":
# destroy-time provisioners run right before their own resource is torn down, and Terraform
# destroys dependents before what they depend on. So this resource must be created (and thus
# destroyed) strictly *between* helm_release and the node pool -- depends_on the node pool (so
# it's destroyed before the node pool, while the cluster/CSI driver are still alive) while
# helm_release depends on THIS resource instead of the node pool directly (so helm is fully
# uninstalled -- and its Pods released their PVCs -- before this runs; deleting a PVC still in
# use by a live Pod hangs on Kubernetes' own pvc-protection finalizer).
resource "null_resource" "cleanup_pvcs" {
  depends_on = [oci_containerengine_node_pool.this]

  triggers = {
    cluster_id = oci_containerengine_cluster.this.id
    region     = var.region
  }

  provisioner "local-exec" {
    when = destroy
    # `|| true` throughout: this is best-effort cleanup, not a required step -- a missing
    # kubectl binary or an already-gone cluster must never block the rest of the destroy.
    command = <<-EOT
      oci ce cluster create-kubeconfig --cluster-id ${self.triggers.cluster_id} --region ${self.triggers.region} --file /tmp/omnigate-destroy-kubeconfig --token-version 2.0.0 || true
      KUBECONFIG=/tmp/omnigate-destroy-kubeconfig kubectl delete pvc --all --all-namespaces --wait=true --timeout=120s || true
      rm -f /tmp/omnigate-destroy-kubeconfig
    EOT
  }
}

# Signs the OIDC login state/nonce cookie. Every replica must share the same value or a login that
# starts on one pod cannot finish on another (thinkingsense-ai/Server#12, fixed in v0.10.4).
# Generated once and kept in state, so it stays stable across applies and scale changes.
resource "random_password" "oidc_state_secret" {
  length  = 48
  special = false
}

locals {
  # The app builds its provider-discovery URL straight from the issuer, so a bare domain such as
  # "dev-abc.us.auth0.com" (what a provider's dashboard shows as "Domain") makes every sign-in start
  # return HTTP 500 (confirmed live). Add the scheme when it is missing.
  oidc_issuer = var.oidc_issuer == "" ? "" : (startswith(var.oidc_issuer, "http") ? var.oidc_issuer : "https://${var.oidc_issuer}")
}

resource "helm_release" "omnigate" {
  name  = "omnigate"
  chart = "${path.module}/helm/omnigate"
  # The omnigate pods wait for the optional TPC-H loader, which takes several minutes at scale factor 1.
  timeout    = var.enable_tpch_demo ? 2400 : 600
  depends_on = [null_resource.cleanup_pvcs, null_resource.adb_acl_add, null_resource.adb_acl_cleanup]

  # The helm provider does not notice an edited local chart on its own: with `version:` unchanged in Chart.yaml,
  # `terraform plan` reported "no changes" against a stale release (thinkingsense-ai/Docker#11). A hash of every
  # file in the chart is passed as a value (no template reads it), so any template or values edit changes the
  # release's inputs and the next apply upgrades it.
  set {
    name  = "chartContentHash"
    value = sha1(join("", [for f in sort(fileset("${path.module}/helm/omnigate", "**")) : filesha1("${path.module}/helm/omnigate/${f}")]))
  }
  set {
    name  = "image.repository"
    value = var.image_repository
  }
  set {
    name  = "image.tag"
    value = var.image_tag
  }
  set {
    name  = "image.pullUsername"
    value = var.image_pull_username
  }
  set_sensitive {
    name  = "image.pullAuthToken"
    value = var.image_pull_auth_token
  }
  set_sensitive {
    name  = "omnigate.license"
    value = var.omnigate_license
  }
  set_sensitive {
    name  = "omnigate.authUsers"
    value = local.omnigate_auth_users_computed
  }
  set {
    name  = "seedDemoQuestions.enabled"
    value = "true"
  }
  set {
    name  = "seedDemoQuestions.adminUser"
    value = var.omnigate_admin_username
  }
  set_sensitive {
    name = "seedDemoQuestions.adminPassword"
    # The provider parses values like `helm --set`: a comma splits the value and a leading brace starts a list. Escape those
    # (and the backslash itself) so the password goes in byte for byte.
    type  = "string"
    value = replace(replace(replace(replace(var.omnigate_admin_password != "" ? var.omnigate_admin_password : var.omnigate_app_password, "\\", "\\\\"), ",", "\\,"), "{", "\\{"), "}", "\\}")
  }
  set {
    name  = "tls.enabled"
    value = var.enable_https
  }
  set {
    name  = "tls.httpsOnly"
    value = var.tls_https_only
  }
  set_sensitive {
    name  = "tls.keystore"
    value = var.tls_keystore_base64
  }
  set_sensitive {
    name  = "tls.keystorePassword"
    value = var.tls_keystore_password
  }
  set_sensitive {
    name  = "omnigate.adminApiToken"
    value = var.omnigate_admin_api_token
  }
  set {
    name  = "omnigate.oidc.issuer"
    value = local.oidc_issuer
  }
  set {
    name  = "omnigate.oidc.clientId"
    value = var.oidc_client_id
  }
  set_sensitive {
    name  = "omnigate.oidc.clientSecret"
    value = var.oidc_client_secret
  }
  set {
    name  = "omnigate.oidc.scopes"
    value = var.oidc_scopes
  }
  set {
    name  = "omnigate.oidc.adminUsers"
    value = var.oidc_admin_users
  }
  set {
    name  = "omnigate.oidc.adminGroups"
    value = var.oidc_admin_groups
  }
  set {
    name  = "resources.omnigate.limits.memory"
    value = "${var.omnigate_memory_limit_gb}Gi"
  }
  set {
    name  = "omnigate.maxRamPercentage"
    value = var.omnigate_max_ram_percentage
  }
  set {
    name  = "omnigate.parallelJoinMinRows"
    value = var.omnigate_parallel_join_min_rows
  }
  set {
    name  = "omnigate.remoteJoinEnabled"
    value = var.omnigate_remote_join_enabled
  }
  set {
    name  = "omnigate.debugFederation"
    value = var.omnigate_debug_federation
  }
  set {
    name  = "demoDataset"
    value = var.demo_dataset
  }
  # ABBA (optional): the chart-only agency-risk pack is added to whatever demo data was chosen (all-packs means all six).
  set {
    name  = "agency.enabled"
    value = local.abba_on
  }
  set {
    name  = "agency.workflows.enabled"
    value = local.abba_workflows
  }
  set {
    name  = "agency.feed.enabled"
    value = local.abba_feed
  }
  set {
    name  = "agency.tour.readOnly"
    value = local.abba_tour
  }
  dynamic "set" {
    for_each = local.abba_on && local.abba_workflows_image != "" ? [1] : []
    content {
      name  = "agency.workflows.image"
      value = local.abba_workflows_image
    }
  }
  dynamic "set" {
    for_each = local.abba_on && local.abba_image != "" ? [1] : []
    content {
      name  = "agency.image"
      value = local.abba_image
    }
  }
  dynamic "set" {
    for_each = local.abba_on ? [1] : []
    content {
      name  = "demoDatasets"
      value = "{${var.demo_dataset == "all-packs" ? "supply-chain,manufacturing,it-risk,smithsonian,bom,treasury" : var.demo_dataset},agency-risk}"
    }
  }
  set {
    name  = "tpch.enabled"
    value = var.enable_tpch_demo
  }
  set {
    name  = "tpch.lineitemStore"
    value = var.tpch_lineitem_store
  }
  set {
    name  = "tpch.scaleFactor"
    value = var.tpch_scale_factor
  }
  set_sensitive {
    name  = "omnigate.oidcStateSecret"
    value = random_password.oidc_state_secret.result
  }
  set_sensitive {
    name  = "omnigate.llmApiKey"
    value = var.omnigate_llm_api_key
  }
  set {
    name  = "omnigate.llmModel"
    value = var.omnigate_llm_model
  }
  set_sensitive {
    name  = "omnigate.appUsers"
    value = local.omnigate_app_users_computed
  }
  set {
    name  = "omnigate.exposeWireProtocols"
    value = var.expose_wire_protocols
  }
  set {
    name  = "omnigate.replicaCount"
    value = var.omnigate_replica_count
  }
  # clusterEnabled is derived, not a separate variable, same convention configDb.external
  # establishes right below: real Ignite cluster mode turns on automatically the moment more than
  # one replica is requested, rather than needing a second setting kept in sync with the first.
  # Safe regardless of which image is deployed -- a FREE-edition image logs a warning and runs
  # single-node anyway (see com.omnigate.cluster.OmniGateCluster#isAllowed), so this only takes
  # real effect once image_repository/image_tag point at a commercial build. That's deliberate:
  # this stack's own public wizard never exposes an edition choice (see schema.yaml), so which
  # image gets deployed -- and therefore whether this flag does anything -- is entirely an
  # operator-controlled `image_repository`/`image_tag` override, not a stack-level "edition" field.
  set {
    name  = "omnigate.clusterEnabled"
    value = var.omnigate_replica_count > 1
  }
  # configDb.external is derived, not a separate variable: true the moment a real config-DB URL
  # is supplied, so a deployer setting omnigate_replica_count > 1 without also filling in the
  # config-DB variables gets the chart's own real `required` validation error (see
  # helm/omnigate/templates/secrets.yaml) instead of a silently-ignored setting.
  set {
    name  = "omnigate.configDb.external"
    value = var.omnigate_config_db_url != ""
  }
  set {
    name  = "omnigate.configDb.configDbUrl"
    value = var.omnigate_config_db_url
  }
  set {
    name  = "omnigate.configDb.configDbUser"
    value = var.omnigate_config_db_user
  }
  set_sensitive {
    name  = "omnigate.configDb.configDbPassword"
    value = var.omnigate_config_db_password
  }
  set {
    name  = "omnigate.dataVolumeSize"
    value = "${var.omnigate_data_storage_gb}Gi"
  }
  set {
    name  = "postgres.storageSize"
    value = "${var.postgres_storage_gb}Gi"
  }
}

# Polls the Ask app Service's own LoadBalancer status until OCI assigns it a public IP, so the
# ask_app_url output is usually correct on the first `apply` instead of a placeholder. Confirmed
# live: this was previously a hardcoded "<pending-lb-ip>" string that never even tried to read
# the real status -- OCI's LB IP assignment is asynchronous and routinely still pending the
# instant `helm_release.omnigate` (whose own `wait` only covers the Service object existing, not
# its cloud-side LB) finishes, so a one-shot Terraform read races the same gap.
#
# Talks to the Kubernetes API directly via curl + a freshly generated OCI token, rather than
# `kubectl` -- confirmed live elsewhere in this stack that Resource Manager's job runner has
# python3, curl, and the OCI CLI (see password-hash.tf's own comment), but kubectl's presence was
# never actually verified, and provisioning is the wrong place to find out the hard way. Always
# exits 0 with a JSON result (never fails the apply): an empty `ip` just falls back to the
# `kubectl get svc` instruction below, same as before this fix.
data "external" "ask_app_lb_ip" {
  depends_on = [helm_release.omnigate]

  program = ["bash", "-c", <<-EOT
    set -e
    QUERY=$(cat)
    CLUSTER_ID=$(python3 -c "import json,sys; print(json.load(sys.stdin)['cluster_id'])" <<< "$QUERY")
    REGION=$(python3 -c "import json,sys; print(json.load(sys.stdin)['region'])" <<< "$QUERY")
    SERVER=$(python3 -c "import json,sys; print(json.load(sys.stdin)['server'])" <<< "$QUERY")
    CA_FILE=$(mktemp)
    python3 -c "import json,sys,base64; sys.stdout.buffer.write(base64.b64decode(json.load(sys.stdin)['ca_data']))" <<< "$QUERY" > "$CA_FILE"

    IP=""
    for i in $(seq 1 18); do
      TOKEN=$(oci ce cluster generate-token --cluster-id "$CLUSTER_ID" --region "$REGION" 2>/dev/null \
        | python3 -c "import json,sys; print(json.load(sys.stdin)['status']['token'])" 2>/dev/null || true)
      if [ -n "$TOKEN" ]; then
        IP=$(curl -fsS --cacert "$CA_FILE" -H "Authorization: Bearer $TOKEN" \
          "$SERVER/api/v1/namespaces/default/services/omnigate-omnigate-http" 2>/dev/null \
          | python3 -c "
import json, sys
try:
    ingress = json.load(sys.stdin).get('status', {}).get('loadBalancer', {}).get('ingress', [])
except Exception:
    ingress = []
for entry in ingress:
    ip = entry.get('ip', '')
    if ip and not (ip.startswith('10.') or ip.startswith('192.168.') or
                    any(ip.startswith(f'172.{n}.') for n in range(16, 32))):
        print(ip)
        break
" 2>/dev/null || true)
      fi
      [ -n "$IP" ] && break
      sleep 10
    done

    rm -f "$CA_FILE"
    python3 -c "import json,sys; print(json.dumps({'ip': sys.argv[1]}))" "$IP"
  EOT
  ]

  query = {
    cluster_id = oci_containerengine_cluster.this.id
    region     = var.region
    server     = local.cluster_server
    ca_data    = local.cluster_ca
  }
}

# ABBA: the abba_* variables, or the deprecated agency_* ones an existing stack may still carry (either switches it on; the new image names win).
locals {
  abba_on              = var.install_abba || var.install_agency
  abba_workflows       = var.abba_workflows || var.agency_workflows
  abba_feed            = var.abba_feed || var.agency_feed
  abba_tour            = var.abba_tour || var.agency_tour
  abba_image           = var.abba_image != "" ? var.abba_image : var.agency_image
  abba_workflows_image = var.abba_workflows_image != "" ? var.abba_workflows_image : var.agency_workflows_image
}
