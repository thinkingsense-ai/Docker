# Every variable here is meant to become a Cloud Shell tutorial prompt (see tutorial.md) the same
# way the OCI stack's variables.tf feeds Resource Manager's schema.yaml -- there's no GCP
# equivalent of that schema-driven Console form (see README's "Why no schema.yaml" section), so
# grouping/help text live only here and in tutorial.md instead.

variable "gcp_project_id" {
  description = "GCP project to create the cluster, network, and node pool in. Must already exist and be linked to a billing account."
  type        = string
}

variable "gcp_region" {
  description = "GCP region for the whole stack, e.g. us-central1."
  type        = string
  default     = "us-central1"
}

variable "gcp_zone_suffix" {
  description = "Zone suffix appended to gcp_region for the GKE cluster's location, e.g. \"a\" for us-central1-a. A zonal (not regional) cluster is deliberate -- see gke.tf."
  type        = string
  default     = "a"
}

# --- Application config -------------------------------------------------------------------

variable "omnigate_llm_api_key" {
  description = "Anthropic API key (console.anthropic.com) for NL2SQL -- required, since a stack applied without one deploys fine but can't answer any question."
  type        = string
  sensitive   = true
}

variable "omnigate_llm_model" {
  description = "Anthropic model id used for NL2SQL."
  type        = string
  default     = "claude-sonnet-5"
}

variable "omnigate_app_username" {
  description = "Ask-app login username. Required -- refusing to ship the repo's well-known demo/demo login on a public LoadBalancer."
  type        = string
  default     = "demo"
}

variable "omnigate_app_password" {
  description = "Ask-app login password, plain text. Hashed automatically during apply (see password-hash.tf) using the same PasswordHash utility bundled in the deployed image -- no local Docker or manual hash generation needed."
  type        = string
  sensitive   = true
}

variable "omnigate_admin_username" {
  description = "Login name for the admin console. The admin console, the admin API (/api/query and friends) and the /mcp endpoint require this login (or a token), so they are not open to the internet."
  type        = string
  default     = "admin"
}

variable "omnigate_admin_password" {
  description = "Admin console password, plain text, hashed during apply like omnigate_app_password. Leave blank to use the Ask-app password for the admin login as well; set a different one if you will share the Ask-app login with other people."
  type        = string
  sensitive   = true
  default     = ""
}

variable "omnigate_admin_api_token" {
  description = "Optional bearer token (any long random string) that grants admin-role access to the admin API, for scripts. Blank = none."
  type        = string
  default     = ""
  sensitive   = true
}

variable "allowed_client_cidrs" {
  description = "Comma-separated CIDR ranges (for example 203.0.113.7/32) that may reach OmniGate's web port. Blank leaves it open to the internet, which is what a first try-out needs. Worth setting once real data is connected, as one more layer on top of the logins."
  type        = string
  default     = ""
}

variable "expose_wire_protocols" {
  description = "Also expose the Oracle/Postgres/MySQL wire-protocol ports (1521/5433/3306) via a second public LoadBalancer, in addition to the HTTP admin console/Ask app on 8080. Off by default -- these protocols carry their own auth per connection, but there's no reason to expose them publicly unless you actually plan to connect a wire-protocol client from outside the cluster."
  type        = bool
  default     = false
}

# --- Image ----------------------------------------------------------------------------------

variable "omnigate_license" {
  description = "Commercial subscribers: the signed licence token (ts1.<payload>.<signature>) we issued to you. It lets the free image run as the commercial edition, with no image swap and no registry credential. Blank keeps any licence already in the cluster (set earlier here or with scripts/set-licence.sh), so an unrelated apply never removes it. See COMMERCIAL.md."
  type        = string
  default     = ""
  sensitive   = true
}

variable "image_repository" {
  description = "Fully-qualified Artifact Registry path for the omnigate image. Defaults to the publisher's own pre-built image -- deployers should not need to build anything themselves."
  type        = string
  default     = "us-docker.pkg.dev/thinkingsense/omnigate/omnigate"
}

variable "image_tag" {
  description = "Image tag to deploy. Pinned to a specific release rather than \"latest\" -- the \"latest\" tag was deliberately removed from the Artifact Registry repo, so this must always name a real, currently-published tag (see the \"Image\" section in README.md for how to check what's actually there)."
  type        = string
  default     = "v0.10.25"
}

variable "image_pull_username" {
  description = "Only for the commercial edition: the OCIR login (\"<namespace>/<user>\") for the private omnigate-commercial repository, given to you with your subscription. Leave blank for the public free image. See ../../scripts/switch-edition-gke.sh."
  type        = string
  default     = ""
}

variable "image_pull_auth_token" {
  description = "Password half of image_pull_username: the OCIR Auth Token given to you with your subscription. Blank for the free image."
  type        = string
  sensitive   = true
  default     = ""
}

# --- Compute sizing ---------------------------------------------------------------------------
# Unlike OCI's Always Free Ampere A1 allocation, GCP has no free compute shape generous enough to
# actually run this (its free tier is one e2-micro, nowhere near the omnigate container's own 1
# vCPU / 1Gi request). These defaults are a modest, real-money size, not a free one -- said
# plainly rather than implied by an "Always Free"-style comment the way the OCI stack's has.

variable "node_pool_size" {
  description = "Number of worker nodes."
  type        = number
  default     = 1
}

variable "node_machine_type" {
  description = "Machine type for the node pool. t2a-standard-2 (2 vCPU / 8GB, Ampere/arm64) -- confirmed live: the published omnigate image is arm64-only (no amd64 manifest), same reason the AWS stack deliberately runs Graviton/arm64 EKS nodes (see omnigateeksstack/README.md) instead of a default x86 node group. An e2-* (amd64) node pool here fails every pod with ErrImagePull/\"no match for platform in manifest\"."
  type        = string
  default     = "t2a-standard-2"
}

variable "node_boot_disk_gb" {
  description = "Boot disk size (GB) per node. The omnigate image itself is a few GB (bundles a compiled llama-server + a local embedding model), so the default here is larger than a bare-minimum node."
  type        = number
  default     = 50
}

# --- Demo data -------------------------------------------------------------------------------

variable "demo_dataset" {
  description = "Which demo data a new install gets: supply-chain (the default), it-risk, bom (manufacturing bill of materials and sourcing), treasury (cash, payables, hedges and debt), or all-packs (every demo pack at once; see \"All demo packs at once\" in README.md). Read on a fresh install only: changing it on an existing release does not reseed."
  type        = string
  default     = "supply-chain"
  validation {
    condition     = contains(["supply-chain", "it-risk", "bom", "treasury", "all-packs"], var.demo_dataset)
    error_message = "demo_dataset must be supply-chain, it-risk, bom, treasury or all-packs."
  }
}

# --- ABBA (optional second front end) -----------------------------------------------------

variable "install_agency" {
  description = "Deprecated: use install_abba. Still honoured for one release (either one switches it on). Install ABBA for IT Risk beside the Ask app: a risk-management screen set (watch, exposure, priorities, notifications, problem records) with its own address and the same sign-in. It adds the IT-risk investigation data (schemas rca, estate and register; 39 approved questions with the IT-risk pack), the embedding model and Workspaces, and needs about 1 GiB more memory than the Ask app alone: use nodes of 8 GiB or more."
  type        = bool
  default     = false
}

variable "agency_workflows" {
  description = "Deprecated: use abba_workflows. Still honoured for one release (either one switches it on). Commercial edition only, and only with install_agency: run the ABBA workflows (incident brief, vulnerability exception, risk assessment, major-incident decision) behind the app's workflow API. Needs the commercial licence and the admin API token. Nothing is ever sent to a real system: write-back is a dry run."
  type        = bool
  default     = false
}

# --- Storage ---------------------------------------------------------------------------------

variable "postgres_storage_gb" {
  description = "Persistent Disk size for the seeded Postgres backend."
  type        = number
  default     = 5
}

variable "omnigate_data_storage_gb" {
  description = "Persistent Disk size for OmniGate's own ConfigStore (admin-set config, e.g. an API key entered live in the UI -- this is what needs to survive a pod restart)."
  type        = number
  default     = 2
}

# --- HTTPS (optional) -----------------------------------------------------------------------

variable "enable_https" {
  description = "Serve HTTPS (on by default). With no keystore below, the app makes a self-signed certificate at first start, which encrypts traffic but makes browsers show a \"not trusted\" warning until you supply your own certificate. Turn off only if something in front of OmniGate already provides HTTPS."
  type        = bool
  default     = true
}

variable "tls_keystore_base64" {
  description = "Optional: your own certificate for HTTPS. A PKCS12 keystore (certificate plus private key), base64-encoded, for the address people will browse to. Leave blank to use the automatic self-signed certificate."
  type        = string
  default     = ""
  sensitive   = true
}

variable "tls_keystore_password" {
  description = "Password of the PKCS12 keystore above. Required when a keystore is given."
  type        = string
  default     = ""
  sensitive   = true
}

variable "tls_https_only" {
  description = "With HTTPS on: close plain HTTP on the load balancer (port 8080), so passwords and answers never travel unencrypted. On by default; turn off to also allow plain HTTP."
  type        = bool
  default     = true
}

variable "agency_image" {
  description = "Deprecated: use abba_image. Still honoured for one release (either one switches it on). Optional. The image ABBA runs from. Blank = the one this release names (us-docker.pkg.dev/thinkingsense/omnigate/agency). Set it to run your own build or a mirror in your own registry."
  type        = string
  default     = ""
}

variable "agency_feed" {
  description = "Deprecated: use abba_feed. Still honoured for one release (either one switches it on). Only with install_agency: run a small pod that reads 12 public news and advisory feeds every 30 minutes and lists the matching stories on the Watch screen (headlines and links only, no article text). Needs access to the public internet. The publishers' reuse terms have not been reviewed: your decision."
  type        = bool
  default     = false
}

variable "agency_tour" {
  description = "Deprecated: use abba_tour. Still honoured for one release (either one switches it on). Only with install_agency: a Quickstart tour button for the ABBA screens that only read (events under review, sources, problem record, exposure, priorities, notifications). It signs in nobody else and starts no run."
  type        = bool
  default     = false
}

variable "agency_workflows_image" {
  description = "Deprecated: use abba_workflows_image. Still honoured for one release (either one switches it on). Optional. The image the ABBA workflow worker and gateway run from (commercial edition only). Blank = the one this release names (us-docker.pkg.dev/thinkingsense/omnigate/agency-workflows)."
  type        = string
  default     = ""
}

# The ABBA names (the Agency names above are deprecated aliases for one release)

variable "install_abba" {
  description = "Install ABBA for IT Risk beside the Ask app: a risk-management screen set (watch, exposure, priorities, notifications, problem records) with its own address and the same sign-in. It adds the IT-risk investigation data (schemas rca, estate and register; 39 approved questions with the IT-risk pack), the embedding model and Workspaces, and needs about 1 GiB more memory than the Ask app alone: use nodes of 8 GiB or more."
  type        = bool
  default     = false
}

variable "abba_workflows" {
  description = "Commercial edition only, and only with install_abba: run the ABBA workflows (incident brief, vulnerability exception, risk assessment, major-incident decision) behind the app's workflow API. Needs the commercial licence and the admin API token. Nothing is ever sent to a real system: write-back is a dry run."
  type        = bool
  default     = false
}

variable "abba_image" {
  description = "Optional. The image ABBA runs from. Blank = the one this release names (us-docker.pkg.dev/thinkingsense/omnigate/agency). Set it to run your own build or a mirror in your own registry."
  type        = string
  default     = ""
}

variable "abba_feed" {
  description = "Only with install_abba: run a small pod that reads 12 public news and advisory feeds every 30 minutes and lists the matching stories on the Watch screen (headlines and links only, no article text). Needs access to the public internet. The publishers' reuse terms have not been reviewed: your decision."
  type        = bool
  default     = false
}

variable "abba_tour" {
  description = "Only with install_abba: a Quickstart tour button for the ABBA screens that only read (events under review, sources, problem record, exposure, priorities, notifications). It signs in nobody else and starts no run."
  type        = bool
  default     = false
}

variable "abba_workflows_image" {
  description = "Optional. The image the ABBA workflow worker and gateway run from (commercial edition only). Blank = the one this release names (us-docker.pkg.dev/thinkingsense/omnigate/agency-workflows)."
  type        = string
  default     = ""
}
