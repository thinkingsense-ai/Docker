# omnigateaksstack — Azure Bicep/ARM stack

ThinkingSense is a governed ontology platform for the enterprise. This stack deploys OmniGate —
ThinkingSense's federated query engine — along with the Ask App and a seeded three-schema
supply-chain demo, onto a new AKS cluster. Same seeded demo as the AWS, OCI, and GCP stacks: a
real supply-chain scenario across `suppliers`, `inventory`, `procurement` Postgres schemas,
registered as three federated backends — see `helm/omnigate/templates/secrets.yaml`. Try asking:
*"List each purchase order whose shipment status is IN_TRANSIT and whose supplier country is
Vietnam, including po_id, sku, quantity ordered, carrier, eta_date, and current warehouse
qty_on_hand for that sku"* (see `fixtures/supply-chain/README.md` in this repo's root for the
expected answer).

![OmniGate on AKS — network architecture](architecture.svg)

Deployers don't need to build or push the OmniGate app image themselves — `imageRepository`
defaults to the publisher's GCP Artifact Registry mirror (`us-docker.pkg.dev/thinkingsense/omnigate/omnigate`).

## Clean-room validated on a real Azure subscription

Deployed successfully end to end against a real subscription (`westus2`) — VNet, AKS cluster,
managed identity, role assignment, deployment script, Postgres, and the OmniGate app itself all
came up clean and the Ask app served real HTTP traffic through its public LoadBalancer IP.
Getting there took eight iterations and surfaced nine real, live-confirmed bugs — all already
fixed in this stack, not hypothetical caveats:

- **AKS's Azure CNI defaults its Service CIDR to `10.0.0.0/16`**, which fully overlapped this
  stack's own VNet (also `10.0.0.0/16`) — cluster creation failed outright with
  `ServiceCidrOverlapExistingSubnetsCidr`. Fixed by pinning `serviceCidr`/`dnsServiceIP` to
  `10.1.0.0/16` in `modules/aks.bicep`, outside the VNet's address space.
- **The `deploymentScripts` AzureCLI container is Alpine-based (`apk`), not Azure Linux
  (`tdnf`)** as first assumed — and ships with neither `curl`, `openssl`, nor a JRE by default.
  The very first `curl` call failed with `curl: command not found`; after adding curl+JRE, Helm's
  own install script then failed needing `openssl` for checksum verification. Fixed by installing
  all three together (`apk` first, `tdnf`/`apt-get` as defensive fallbacks) before anything else
  needs them.
- **OCI's OCIR registry rejects external pulls from a Free Tier tenancy.** A pod hit
  `ImagePullBackOff` / `403 Forbidden: "unknown: Free tier account is not supported."` pulling
  `ocir.us-phoenix-1.oci.oraclecloud.com/ax8tpjdxhykk/omnigate:latest` — the path the AWS stack's
  README documents pulling directly. This is likely the real reason the GCP stack mirrors the
  image into its own Artifact Registry rather than pulling OCIR directly too (previously assumed
  to be a performance choice, not a workaround for this). Fixed by switching `imageRepository`'s
  default to that GCP mirror.
- **`OMNIGATE_APP_USERS` silently failed to enable login.** The app's own
  `AppAuthConfig.parse` requires exactly 5 colon-separated fields
  (`username:salt:hash:roles:attrs`) and silently *skips* any entry that doesn't split into 5 — no
  error, no crash, just `web UI business-user login disabled` and an unusable login page. The
  script built `username:hash` (3 fields), missing the trailing `::` for the empty roles/
  attributes fields that OCI's `password-hash.tf` and AWS's `handler.py` both already append.
  Fixed in `modules/deploymentScript.bicep`.
- **Hand-escaped JSON in a Bicep triple-quoted string doesn't round-trip.** The script's final
  `askAppUrl` output write used shell-escaped quotes (`\\"..\\"`) inside `'''...'''`, producing
  malformed JSON — ARM rejected the *entire* deployment with `DeploymentScriptInvalidOutputs` even
  though the Helm install had already succeeded. Fixed by building the output with Python's
  `json.dumps` instead of shell escaping.
- **`az aks get-credentials` does not install `kubectl`** — it only writes a kubeconfig file. The
  script's own LB-IP-polling loop called `kubectl get svc`, which silently failed `kubectl: not
  found` every iteration for the full 300s (masked by that loop's `2>/dev/null || true`, which was
  meant to tolerate "no IP yet," not "no kubectl"), always falling through to a "pending" output
  even once the LoadBalancer had a real IP. Fixed by running `az aks install-cli` right after
  fetching credentials.
- **Ampere Altra (`Standard_D2ps_v5`) regional availability is genuinely narrow.** Unlike AWS
  Graviton (broadly available) or OCI's Always Free A1 (available in every Always Free region),
  `az vm list-skus --size Standard_D2ps_v5 --location <region>` returned: **unavailable** in
  `eastus`, `eastus2`, and `westeurope`; present but subscription-restricted on some zones in
  `centralus`/`southcentralus`; cleanly available (all 3 zones, no restrictions) in **`westus2`**.
  Not a bug to fix — a real regional constraint to document (see "Known unknowns" below).
- **The Portal's "Deploy to Azure" button failed with a CORS error on the very first real
  click.** `v1.0.0` pointed both the template and `createUIDefinitionUri` at GitHub
  release-asset URLs (`.../releases/download/...`), which redirect through
  `release-assets.githubusercontent.com` and send no `Access-Control-Allow-Origin` header at all —
  the Portal's client-side `fetch()` failed with "There was an error downloading the template ...
  enabled CORS policy on the endpoint" for both files. `raw.githubusercontent.com` does send
  `Access-Control-Allow-Origin: *`, but only for files actually committed to the repo at a given
  ref. Fixed in `v1.0.1` by committing `azuredeploy.json` (previously release-asset-only, see
  "What's here") and repointing the docs site's Deploy button and `createUIDefinitionUri` at
  `raw.githubusercontent.com` pinned to the release tag. The CLI path was never affected — CORS is
  enforced by browsers, not `az` — so it still works fine against either release's assets.
- **`createUiDefinition.json`'s own field defaults silently drifted from `main.bicep`'s parameter
  defaults.** When `imageRepository`'s default was fixed from the broken OCIR path to the GCP
  mirror (see above), only `main.bicep` got updated — `createUiDefinition.json`'s `imageRepository`
  TextBox kept its own separate `defaultValue`, still the broken OCIR path. **The Portal wizard
  populates every field from `createUiDefinition.json`'s own defaults, not from the ARM template's
  parameter defaults** — so a real deploy left every field untouched (including
  "Container image repository (advanced)") and still got the broken value, `ImagePullBackOff`
  and all, on the very first real user's first deploy after the CORS fix. `chartSourceUrl` had the
  identical drift (still defaulted to the `main` branch tarball instead of a pinned release tag).
  Fixed in `v1.0.3` by syncing both fields and adding a value-diff check (not just a name-diff
  check, which was already being done and didn't catch this) to "Publishing a release" below.

Also confirmed working as designed, no fixes needed: `managed-csi` is AKS's real default
StorageClass (PVCs for both Postgres and OmniGate's data volume bound with no issues); the
fully-qualified `docker.io/library/postgres:16-alpine` image pulled fine; the
`PGDATA=/var/lib/postgresql/data/pgdata` workaround wasn't strictly needed on Azure Disk but was
harmless to keep; Bicep's `string(bool)` (`"True"`/`"False"`) parses correctly as YAML booleans
through `helm --set`; and `az bicep build`/`az deployment group validate`/`what-if` all still pass
cleanly on the final version.

## Why Azure *can* mirror AWS/OCI's one-click pattern (unlike the GCP stack)

Azure has a direct CloudFormation/Resource-Manager equivalent: ARM templates (authored here as
Bicep, which compiles to ARM JSON) deployed via Azure Resource Manager, with a native "Deploy to
Azure" Portal button that renders a real form from `createUiDefinition.json` — the same role
`schema.yaml` plays for the OCI stack, and `AWS::CloudFormation::Interface` metadata plays inline
for the AWS stack. So this stack follows the AWS/OCI form-driven one-click pattern, not the GCP
stack's Cloud-Shell/plain-Terraform fallback (GCP has no native product that renders a Console
form ahead of a plain Terraform config without a Marketplace-publishing process).

The one primitive Azure lacks that OCI's Terraform has natively is a "run Helm as part of this
deployment" resource. This stack's answer is a `Microsoft.Resources/deploymentScripts` resource
(`modules/deploymentScript.bicep`) — the more direct mirror of AWS's Lambda-backed custom
resource (imperative script, full control) than of OCI's declarative `helm_release` provider, but
notably simpler than AWS's own version: Azure's deploymentScripts container runtime is provided
natively, so there's no ECR-repo-plus-CodeBuild-project bootstrap step the way AWS's own Lambda
container image requires.

## Deploy via the Azure Portal (recommended)

Use the "Deploy to Azure" button on the docs site, or manually:

1. Use the "Deploy to Azure" button (points at `raw.githubusercontent.com` for this release's
   tag — see "What's here" for why it must be that host, not a GitHub release-asset URL).
2. Name a **new resource group** (the wizard requires "Create new" — it won't let you target an
   existing one, deliberately, see the note below) and pick a **region with Ampere Altra (arm64)
   VM availability** — see "Known unknowns" below, this is the one hard regional constraint.
3. Follow the wizard (driven by `createUiDefinition.json`): an Ask-app login (plain text, hashed
   automatically during deployment) and an Anthropic API key — required, since a deployment
   without one comes up fine but can't answer any question. Get a free key from
   [console.anthropic.com](https://console.anthropic.com) before you start. You can also change it later, live, in the app's Admin console under **Models** (`/admin/llm-settings`).
4. Review + create. Takes roughly 15-20 minutes (AKS cluster creation dominates, plus the
   deployment script's Helm install).
5. Once it succeeds, the deployment's **Outputs** tab has `askAppUrl` and `kubeconfigCommand`.

## Deploy via the CLI

```bash
az login
az group create --name omnigate-aks-rg --location westus2  # confirmed live Ampere Altra availability, see below

az deployment group create \
  --resource-group omnigate-aks-rg \
  --template-file main.bicep \
  --parameters appPassword='<plain-text-password>' llmApiKey='<anthropic-api-key>'
```

## Prerequisites in your subscription

- **Ampere Altra (arm64) VM availability and quota** in your target region. Availability: check with
  `az vm list-skus --size Standard_D2ps --location <region> -o table`; if that's empty, pick a
  different region before deploying (see "Known unknowns"). Quota: check with
  `az vm list-usage --location <region> --query "[?name.value=='standardDPSv5Family']" -o table`;
  the limit must be at least **4** (one 2-vCPU node, plus the extra node an upgrade adds). A new
  subscription, including one just upgraded from the free trial, can start at **0 for every ARM VM
  family**. The deployment then fails at Azure's pre-check, before it creates the cluster (only the
  network exists), with `ErrCode_InsufficientVCPUQuota` ("requested 2, remaining 0 for
  standardDPSv5Family"). Request the increase before deploying: in the portal, Subscriptions >
  your subscription > Usage + quotas, filter for "DPSv5", choose the region and ask for 4. It is free;
  if the portal says the request needs a support request, open one (it did on a new pay-as-you-go
  subscription, 2026-10-24). After a failed attempt, delete the leftover resource group.
- IAM permissions to create a VNet, AKS cluster, managed identity, role assignment, and
  deployment script in the target resource group.
- No local build tooling needed — `main.bicep`'s `deploymentScripts` resource runs entirely
  inside Azure; the only thing you need locally is the Azure CLI (or just the Portal).

## What's here

- `main.bicep` — top-level template wiring the three modules below; the parameters here map
  1:1 onto `createUiDefinition.json`'s form fields.
- `modules/network.bicep` — a single VNet + subnet for the AKS node pool. No NAT/private
  cluster — same "simplest thing that works for a getting-started demo" posture as the OCI/GCP
  stacks, not a production-hardened network.
- `modules/aks.bicep` — a single-node-pool AKS cluster, Standard-SKU LoadBalancer (L4 TCP
  passthrough — needed for the Ask app's SSE streaming, same reason the AWS/OCI stacks avoid
  their clouds' classic/L7 LB defaults), arm64 (Ampere Altra) node pool to match the arm64-only
  omnigate image.
- `modules/deploymentScript.bicep` — the `Microsoft.Resources/deploymentScripts` resource that
  computes `OMNIGATE_APP_USERS` (same algorithm as the AWS Lambda / OCI `password-hash.tf`: fetch
  the release jar matching the image tag, run its own bundled `PasswordHash` utility) and then
  runs `helm upgrade --install` against the cluster this same deployment created.
- `createUiDefinition.json` — the Portal form definition, direct analog of the OCI stack's
  `schema.yaml`. Forces "Create new" resource group (`resourceGroup.allowExisting: false`) —
  see "Cleanup" for why: `destroy.sh`/`az group delete` deletes the *entire* resource group, so
  this stack must never share one with anything else.
- `helm/omnigate/` — this stack's own copy of the Helm chart, adapted from the OCI chart: AKS's
  default `managed-csi` StorageClass instead of `oci-bv`, `service.beta.kubernetes.io/azure-load-balancer-internal:
  "false"` instead of OCI's NLB annotation, same seeded three-schema demo, same required
  app-login/API-key pattern.
- `azuredeploy.json` — the compiled output of `main.bicep` (`az bicep build --file main.bicep
  --outfile azuredeploy.json`). **Committed at each release tag**, despite that being exactly the
  kind of generated-artifact drift this repo normally avoids (see `.gitignore`-style reasoning on
  the AWS/OCI stacks) — confirmed live this is not optional for Azure specifically: the Portal's
  "Deploy to Azure" wizard fetches this file (and `createUiDefinition.json`) via a client-side
  browser `fetch()`, which needs a CORS-enabled response. GitHub's release-asset download URLs
  (`.../releases/download/...`, which redirect through `release-assets.githubusercontent.com`)
  send **no** `Access-Control-Allow-Origin` header and fail in the Portal with "There was an error
  downloading the template from URI ... Ensure that ... the publisher has enabled CORS policy on
  the endpoint" — confirmed live, this is exactly the error hit on the first real user's first
  click. `raw.githubusercontent.com` **does** send `Access-Control-Allow-Origin: *`, but only
  serves files that actually exist in the repo tree at a given ref — hence committing this file
  and referencing it via `raw.githubusercontent.com/thinkingsense-ai/Docker/<tag>/resource-manager/omnigateaksstack/azuredeploy.json`
  instead of a release asset. The CLI path (`az deployment group create --template-uri`) has no
  such constraint — CORS is a browser thing, not a CLI thing — so the release-asset URL is still
  fine there, and is what `azuredeploy.json` is also still attached to each release for.
- `verify.sh` — guided post-deploy check: fetches cluster credentials, checks pods/Services, waits
  for the LoadBalancer's public IP, and actually `curl`s the Ask app to confirm it's serving (not
  just that Kubernetes reports the pod as `Running`) — see "Verifying the deployment" below.
- `destroy.sh` — guided teardown: confirms, then deletes the resource group. Much simpler than the
  GCP stack's `destroy.sh` — see "Cleanup" below for why.

## Image

The default `imageRepository` is the GCP stack's own Artifact Registry mirror — it's
**arm64-only** (no amd64 manifest), same as the AWS and GCP stacks' own image dependency.

> **Leave the "Container image repository (advanced)" field at its default unless you have a
> specific reason to change it.** OCI's own OCIR registry rejects external/anonymous pulls
> against a Free Tier tenancy (confirmed live: `ImagePullBackOff` / `403 Forbidden: "unknown:
> Free tier account is not supported"`) — the AWS stack's README documents pulling from it
> directly, and an earlier draft of this stack assumed the same, but that path does not actually
> work cross-cloud. If a deploy hits `ImagePullBackOff` on the `omnigate` pod, check
> `kubectl describe pod -l app.kubernetes.io/component=omnigate` for exactly this error, and fix
> it live without a full redeploy: `helm upgrade omnigate ./helm/omnigate --reuse-values --set
> image.repository=us-docker.pkg.dev/thinkingsense/omnigate/omnigate`.

**No `:latest` tag** — deliberately removed from the registry, same fix applied to the AWS/OCI/GCP
stacks (see this repo's `c09dd7c`/`cdf6630` commits). Confirmed live: `:latest` had silently
stopped tracking new app releases — frozen at `v0.6.0`'s content for two releases (`v0.7.0`,
`v0.8.0`), because those releases were only ever published to a different registry this stack
never pulled from. Every deploy that trusted `:latest` was actually getting a two-releases-stale
image without anyone noticing. `imageTag` now defaults to a pinned release (`v0.10.5` as of this
writing) instead. Before assuming a tag exists, check what's actually published:

```bash
gcloud artifacts docker tags list us-docker.pkg.dev/thinkingsense/omnigate/omnigate --project=thinkingsense
```

Bump `imageTag`'s default deliberately (this stack and the others, kept symmetric) whenever a
newer free-edition image is built and pushed — never point it back at `:latest`.

## Known unknowns (read before your first real deploy)

Everything that was genuinely unconfirmed before the clean-room pass above is now either fixed or
confirmed working (see that section). One real, unfixable-by-this-stack constraint remains:

- **Ampere Altra regional availability.** Unlike AWS Graviton (broadly available in nearly every
  region) or OCI's Always Free A1 (available in every Always Free region), Azure's Ampere Altra
  `Dps`/`Eps` v5-family VMs are genuinely narrower in regional availability — confirmed
  unavailable in `eastus`, `eastus2`, and `westeurope`; cleanly available in `westus2` (see above).
  `nodeVmSize` defaults to `Standard_D2ps_v5` and `location` has no hardcoded default (falls back
  to the resource group's own location) — pick `westus2`, or run `az vm list-skus --size
  Standard_D2ps_v5 --location <region>` for whichever region you actually want, before deploying.
  The bigger-lift alternative (out of scope for this stack) is getting a multi-arch amd64+arm64
  manifest published for the omnigate image and switching to a universally-available `Dsv5`/`Dsv4`
  SKU instead.

## Commercial edition

Customers with a commercial subscription switch a running stack to the commercial image in place, without rebuilding anything:
see `COMMERCIAL.md`.

## HTTPS (on by default)

The app serves HTTPS itself (the load balancer is a plain TCP pass-through, so the certificate is the app's own), and plain HTTP on port 8080 is
closed on the load balancer. Your address is `https://<load-balancer>/`.

- **No certificate supplied (the default):** the pod makes a self-signed certificate the first time it starts. It names the load balancer's address
  (the app rejects an HTTPS request whose `Host` the certificate does not name), is kept on the data volume so it survives restarts, and is made
  again if the address changes. Traffic is encrypted, but browsers show a "not trusted" warning until you supply your own certificate.
- **Your own certificate:** give a PKCS12 file (certificate and private key, base64-encoded) and its password in the deploy form. It replaces the
  automatic one; changing it restarts the app. It must name the address people browse to (a hostname you point at the load balancer is the usual
  choice; with a certificate for a name, browse by that name).
- **Switches:** **Serve HTTPS** (on) and **HTTPS only** (on, closes 8080). Turn HTTPS off only if something in front of OmniGate already provides it;
  turn HTTPS only off to also allow plain HTTP on 8080.
- **Scripts:** `verify-secure-deploy.sh` and the switch scripts accept the self-signed certificate (`curl -k`); `VERIFY_CA=<ca.pem>` verifies against a CA. `verify-secure-deploy.sh` finds a table to query by trying each demo pack's first table (supply-chain, IT risk, BOM, Treasury, all-packs); `VERIFY_SQL="SELECT ..."` runs your own statement instead (needed for a deployment with other data).
- **Not covered yet:** certificate renewal (a supplied certificate needs replacing before it expires) and automatic certificates for a hostname (Let's Encrypt).

**Upgrading or rolling back a running deployment:** see [UPGRADING.md](https://github.com/thinkingsense-ai/Docker/blob/main/UPGRADING.md) (how to upgrade the stack and the app, what to back up first, and what to do if an upgrade fails).

**Backing up and restoring:** see [BACKUP-AND-RESTORE.md](https://github.com/thinkingsense-ai/Docker/blob/main/BACKUP-AND-RESTORE.md) (two scripts, tested end to end on OCI, AWS and Azure).

## Parts and quotes demo data

Besides the supply-chain tables, the demo database holds a small, invented robotics-hardware data set, so questions about *sourcing* have something
to answer: two assemblies (a robot joint module `JM-200` and a gripper `GR-50`) with their bills of materials, 15 parts (custom and catalog), seven
standard catalog items and how closely each part matches one, supplier capabilities and certifications, and nine requests for quote with 18 quotes.

| Schema | New tables |
| --- | --- |
| `suppliers` | `supplier_capabilities`, `supplier_certifications` (and four more suppliers, ids 5 to 8) |
| `inventory` | `parts`, `assemblies`, `bom_lines`, `catalog_items`, `part_equivalences` |
| `procurement` | `rfqs`, `quotes` |

- **Why not a fourth schema.** Each schema is one data source, and the free edition allows three, so the new tables live in the existing schemas and
  questions still join across all three.
- **How it gets there.** An init container, `ensure-manufacturing-demo`, runs on every pod start and creates the tables only when `inventory.parts` does
  not exist yet, in one transaction. A new install and an upgraded stack end up the same, and a restart never touches the rows. It does nothing if the
  three original demo tables are missing (a replaced demo database).
- **Six more trusted questions** about it are approved with the five above (single-source parts, quotes that miss the need date, a supplier that cannot
  hold a tolerance, custom parts a catalog item could replace, certification expiry, custom against catalog parts in a bill of materials).
- **Turning it off.** Set `manufacturingDemo.enabled=false` in the chart values. That stops it being added and the extra questions being approved; tables
  already created stay until you drop them.

## BOM / sourcing and Treasury demo data

Two more standalone demo sets, both invented data, chosen with the chart value `demoDataset` on a fresh install (they replace the
supply-chain data; changing the value on an existing release does not reseed). Choose them with **Demo data** on the Azure Portal form (Advanced step) or the Bicep parameter `demoDataset`, or at the chart level (`--set demoDataset=bom` or `treasury`). Both pull an embedding model, so the cluster
needs outbound access to huggingface.co.

The seed job also gives the chosen set its table descriptions and a few named measures (`files/knowledge-bom.json`, `files/knowledge-treasury.json`), so the admin ontology page shows that pack's tables with their rules. The ontology descriptions are not read when the app writes SQL; the app reads a table's *database* comment. The BOM seed therefore also writes its descriptions as `COMMENT ON TABLE`, which lifted its free-form accuracy on the benchmark from 12.3 to 14.7 of 24 (3 runs, Haiku 5.5; `demos/benchmark`). Treasury's descriptions are not written as database comments yet: they raise its score too, but make some questions fail until the app's per-table decomposition is fixed (Server#93).

- **`bom`**: a mechanical bill-of-materials and sourcing set (3 products, 42 parts, 14 supplier facilities, certificates, quotes,
  nonconformances). One Postgres source, `bom`. 24 trusted questions. Source: `demos/bom-pack`.
- **`treasury`**: corporate cash, payables, hedges, debt and an agent action log. Two sources, Postgres `treasury` and MariaDB `erp`, so four
  of the 24 trusted questions are answered by joining them. Source: `demos/treasury-pack`.

The trusted questions are approved after install (turn on `seedDemoQuestions`), so the Ask app offers them on its first screen. These
two sets also run the embedding model as its own small Deployment (the one `all-packs` uses) and turn on question matching: without it
the approved questions are never used, and every question, even an approved one asked word for word, is written from scratch by the model
(found on the first live deploy of `treasury`). A question that matches an approved one closely is then answered with its saved SQL;
a reworded one falls back to the model, and the pack READMEs measure how much that costs. `it-risk` does not have this yet.

## IT & operational risk demo data (draft)

An alternative demo data set for customer conversations about technology and operational risk at a financial firm: business services with recovery objectives, applications, outages, a risk register against the board's appetite, controls and their tests, key risk indicators, audit issues, third-party vendors and vulnerabilities. Everything in it is invented. It is not on the deploy form; choose it with the chart value `demoDataset=it-risk` (default `supply-chain`) on a **fresh install**.

- **Two data sources, two databases.** The Postgres half is one schema, `risk`; a MariaDB container (`<release>-mariadb`, official `mariadb:11` image, its own volume) holds the `security` database. Questions that join the two are answered by federation. The free edition allows three data sources and the supply-chain set already uses all three, so this set **replaces** the supply-chain, manufacturing and TPC-H data rather than adding to it; see thinkingsense-ai/Server#45.
- **Twelve trusted questions** are approved in place of the supply-chain ones (`files/demo-questions-it-risk.json`; same source as `fixtures/it-risk/`).
- **Accounts.** The app reads Postgres and MariaDB through SELECT-only accounts. MariaDB passwords are generated on first install and kept on upgrade (`<release>-mariadb-secret`, kept on uninstall like the Postgres one); the NetworkPolicy lets only the app's pods connect.
- **Not reseeded.** The data is loaded when the database volume is empty. Setting `demoDataset` on an existing release does not switch it; install a new one.
- **Accuracy.** Not yet measured through the Ask app. On the current app version multi-table questions often fail (thinkingsense-ai/Server#43), so treat this as a draft until that is fixed.

## All demo packs at once (draft)

Choosing **Demo data** = `All packs` on the Azure Portal form (Advanced step; `All packs` is the default), or the Bicep parameter `demoDataset=all-packs`, loads every pack together: supply chain, manufacturing, IT & operational risk, the Smithsonian Open Access sample, BOM / sourcing and Treasury. The Ask app shows them as a pack picker (5 + 6 + 12 + 5 + 24 + 24 = 76 trusted questions, `files/demo-questions-all-packs.json`, the same set as `demos/all-packs/`).

- **Three data sources.** The free edition allows three, so each kind is one source with its schemas discovered inside it (`OMNIGATE_FEDERATION_AUTO_DISCOVER_SCHEMAS`): `pg` (Postgres: `suppliers`, `inventory`, `procurement`, `risk`, `smithsonian`, `bom`, `treasury`), `mdb` (MariaDB: `security`, `erp`) and `files` (the museum directory, a CSV in an in-cluster SeaweedFS bucket). Tables are addressed `connector.schema.table`; the CSV is `files.museums`. There are no schema routing rules in this mode (they would rewrite the schema part to the source name).
- **What is added.** A SeaweedFS Deployment with a small volume, a one-off Job that loads the Smithsonian sample and the CSV, and an embedding Deployment (below). The MariaDB StatefulSet is the one `it-risk` uses.
- **Smithsonian data is downloaded.** The 5.4 MB sample is too large for a ConfigMap, so the loader fetches it from a pinned commit of this public repository and refuses a file whose SHA-256 differs (`packs.smithsonianDataUrl` / `smithsonianDataSha256`, changed together). The cluster therefore needs outbound access to `raw.githubusercontent.com`. The app's pods wait for the loader before starting.
- **An embedding model runs next to the app.** The app image carries none, and without one the question bank cannot match a new question to an approved one by meaning (so the approved questions would not be served, and two of the Smithsonian ones would be refused as "I don't have data about..."). `<release>-packs-embed` runs the official llama.cpp server (build b10795, pinned by digest) with nomic-embed-text-v1.5 (Apache-2.0, 84 MB), downloaded from Hugging Face on every start and checked against its SHA-256, so the cluster also needs outbound access to `huggingface.co`. Newer llama.cpp server builds answer "does not support embeddings" for this model, and the server needs `-b 2048 -ub 2048` or it rejects the longer schema descriptions.
- **Partly checked on Azure (2026-11-13).** Deployed in `westus2` from this chart: all pods ran, the app indexed all 76 approved questions and the picker listed six packs. The 76 questions were not asked through the app on that cluster; they were on a live EKS deployment (all 76 answered from the question bank) and on the container setup. The rules the questions follow are in `demos/all-packs/README.md` (for example, across two sources write `CURRENT_DATE - INTERVAL '365' DAY`, not `CURRENT_DATE - 365`).
- **Size.** It adds about 0.35 vCPU and 0.75 GiB of requests (the embedding model and MariaDB) on top of the default demo. On GKE's 2 vCPU / 8 GB node the whole stack ran at about 80% CPU: check the node size (the default `Standard_D2ps_v5`).
- **No row filters.** The compose demo hides non-CC0 Smithsonian records from a "public" login with an access policy. The cloud stacks have one generated login, and every record in this sample is CC0, so no policy is installed.
- **Not reseeded.** Choose it on a fresh install; changing it on an existing deployment does not switch the data. Free-form questions are a different matter: see thinkingsense-ai/Server#43.

## ABBA (optional)

Tick **Install ABBA for IT Risk beside the Ask app** (Advanced step) to add ABBA, a second front end for risk management (Watch, Exposure, Priorities, Notifications, problem records), with its own address and the same sign-in; the deployment's `agencyUrl` output holds it (HTTPS on port 8097 with the same self-signed certificate warning as the Ask app; restrict the allowed client addresses). It adds the IT-risk investigation data and needs about 1 GiB more memory, so use nodes of 8 GiB or more (the default `Standard_D2ps_v5` has 8 GiB). The live news feed and the read-only Quickstart tour are separate ticks. **ABBA workflows** need the commercial edition. The Bicep parameters are `installAgency`, `agencyFeed`, `agencyTour` and `agencyWorkflows`; all are off by default. Status: the form and the deploy script were compiled and rendered, **not yet deployed to a real subscription**.

## Trusted demo questions

After install the stack approves five trusted questions for the seeded supply-chain data (and six about the parts and quotes data below) (`helm/omnigate/files/demo-questions.json`; in the EKS stack under `helm-deployer-lambda/omnigate-chart/files/`), so the Ask app's first screen shows questions that data can answer. Without them the app shows generic examples (sales by region, top products by revenue) that the supply-chain schema cannot answer. A post-install Helm hook Job does it through the admin API using the admin login; it skips questions already present and never fails the deploy.

## Network policy

The chart adds a `NetworkPolicy` that lets only the app's pods open a connection to the demo Postgres (port 5432), so another workload in the cluster
cannot try the database logins. The app's own port is left open, because the load balancer and its clients come from any address (use "allowed client
addresses" to narrow that), and there is no egress rule. Set `networkPolicy.enabled=false` in the chart values to leave it out; add your own
`NetworkPolicy` if something else (a BI tool in another pod, say) must reach the database, since policies add up.

**Kubernetes accepts these objects on every cluster, but only enforces them where the network plugin does.** This stack's AKS cluster uses the Azure CNI plugin with no network policy engine selected (`networkPlugin: azure`, no `networkPolicy`), which does not enforce `NetworkPolicy`. AKS offers Azure Network Policy Manager, Calico and Cilium as engines; the stack sets none.
So today the policy is in place but does nothing on a stack created from this template. Enforcement is a cluster setting, not something the chart can turn on.

Tested on a local k3s cluster (which enforces policies) with the real chart: the app's init containers and pod reached Postgres; a pod without the app's
labels, and a pod in another namespace wearing the app's labels, could not; with the policy deleted the unlabelled pod could. A newly started pod can be
refused for a few seconds before the plugin learns its labels, which the app's retrying init containers ride out. Not tested on AKS.

## Stored settings are encrypted

The app keeps the settings you enter in its console (source passwords, tokens, the model key) in a configuration store on its data volume. The chart sets
`OMNIGATE_CONFIG_ENCRYPTION_KEY`, so these are encrypted at rest with AES-GCM; without it the app's deployment check reports a critical problem and does not
call the installation production ready. The key is generated on the first install and kept on every upgrade, in its own Secret (`<release>-config-key`), which
`helm uninstall` leaves in place. Set `configEncryption.key` (base64, 16, 24 or 32 bytes) to choose your own, or `configEncryption.enabled=false` to leave it off.

**Do not delete that Secret while the data volume remains**: settings encrypted under a key that is lost cannot be read back. Back it up with the data
volume. An app image older than 0.10.12 cannot read encrypted settings, so do not roll back to one once this has run.

## The demo database account

The app reads the demo data as a **SELECT-only** database account, `omnigate_ro`, not as the `postgres` superuser. Questions are answered by SQL the
model writes, so the account that runs it should not be able to change data or read files off the database server (thinkingsense-ai/Server#39 shows
what a superuser account allows).

- **Where it comes from.** An init container, `ensure-readonly-role`, creates the account on every pod start and grants it `SELECT` on every schema of the
  demo database (and on tables added to those schemas later). It also works on a stack that was installed before this existed.
- **Its password** is generated on first install, kept in the `<release>-postgres-ro-secret` Secret and kept on every upgrade. Set `postgres.readOnlyPassword`
  in the chart values to choose your own.
- **What it cannot do.** Every write is refused ("permission denied"), whatever SQL the model produces. Anything that needs to write to the demo
  database (the admin training-data generator, rollups, the optional staging-table speed-up for very large federated joins, which falls back to the normal
  path) is refused too. To let the app write somewhere, register that database as a data source with its own account.
- **A schema an admin creates later** is readable after the next pod restart (new tables in existing schemas are readable at once).
- **The superuser.** The init container, backups and the TPC-H loader use `postgres`. Its password is generated on first install and kept in the
  `<release>-postgres-secret` Secret; the app's own container never receives it. `helm uninstall` leaves that Secret behind on purpose, so a reinstall
  onto the database volume the old release left works (delete the Secret together with the volume to start clean). A stack installed before this keeps
  the password it has, which was `postgres`; to change it, run `ALTER ROLE postgres PASSWORD '<new>'` in the database pod and patch `POSTGRES_PASSWORD` in
  that Secret to match (upgrades read the stored value back, they do not replace it).

## Signing in, and who can reach it

There are two logins. The **Ask app** (business users) uses the username and password you set at deploy time. The **admin
console** (`/admin`), the admin API (`/api/query` and the rest) and the `/mcp` endpoint need the **admin login** (`adminUsername / adminPassword / adminApiToken`;
default user `admin`, and a blank password means the Ask-app password). Earlier versions left these open to anyone who
could reach the load balancer; redeploying an older stack with this version turns the requirement on. Scripts send the admin API
token as `Authorization: Bearer <token>`.

Since app v0.10.5 the Ask app's agent endpoint (`/mcp/agent`) needs the admin API token like the rest of the admin surface. On v0.10.4 and earlier it answered without a login, so keep the address restriction below set on any stack still running those. To limit who can connect, set `allowedClientCidrs` to your address or network. Blank = open to the internet, which suits a first try-out.

## Publishing a release (maintainers)

> **Update (v0.10.8, Docker #72):** the stacks no longer download the app's `omnigate.jar` to hash the login passwords (the hash is
> now computed in the stack itself with a salt that stays the same between applies), so a stack release that becomes "latest" no longer
> breaks a deploy. Keep passing `--latest=false` for stack tags anyway: the app release should stay the repository's Latest.

Follow the same infra-stack release process as the AWS/OCI/GCP stacks (see this repo root's
`CLAUDE.md`): tag as `aks-stack-vX.Y.Z`, and **always pass `--latest=false`** to `gh release
create`/`gh release edit` for this tag — this repo's app releases (`vX.Y.Z`) and infra-stack
releases (`eks-stack-v*`, `oke-stack-v*`, `gke-stack-v*`, and now `aks-stack-v*`) share one GitHub
Releases list, and `modules/deploymentScript.bicep`'s script resolves the app's `omnigate.jar`
asset via `/releases/latest`, exactly like the OCI stack's `password-hash.tf` and the AWS stack's
`handler.py` do. Forgetting this silently breaks every fresh deploy on **all four** clouds until
fixed via `gh release edit <app-tag> --repo thinkingsense-ai/Docker --latest`.

Before tagging:

1. Update `main.bicep`'s `chartSourceUrl` default to point at the tag about to be cut (e.g.
   `.../archive/refs/tags/aks-stack-vX.Y.Z.tar.gz`), not `main` — see "What's here" above.
1a. **Check that every `createUiDefinition.json` field `defaultValue` still matches its
   corresponding `main.bicep` parameter default, not just that the parameter names line up**
   (confirmed live in `v1.0.2`→`v1.0.3`: the names always matched, but `imageRepository`'s and
   `chartSourceUrl`'s *values* had silently drifted — the Portal wizard populates every field from
   `createUiDefinition.json`'s own default, not the ARM template's, so a value-only drift there is
   invisible to a name-diff check and ships a broken deploy to the very next real user). A quick
   script for this:
   ```bash
   python3 -c "
   import json, re
   uidef = json.load(open('createUiDefinition.json'))
   bicep = open('main.bicep').read()
   def find(obj):
       e = {}
       if isinstance(obj, dict):
           if 'name' in obj and 'defaultValue' in obj: e[obj['name']] = obj['defaultValue']
           for v in obj.values(): e.update(find(v))
       elif isinstance(obj, list):
           for i in obj: e.update(find(i))
       return e
   defaults = find(uidef['parameters']['config']); defaults.update(find(uidef['parameters']['steps']))
   for name, uival in defaults.items():
       m = re.search(rf\"param {re.escape(name)} \w+(?:\s*=\s*'([^']*)')?\", bicep)
       if m and m.group(1) is not None and str(uival) != str(m.group(1)):
           print(f'MISMATCH {name}: createUiDefinition={uival!r} main.bicep={m.group(1)!r}')
   "
   ```
2. `az bicep build --file main.bicep --outfile azuredeploy.json` and **commit the output** (see
   "What's here" above for why this file is committed here, unlike the AWS/OCI stacks' equivalent
   build artifacts — it's a hard CORS requirement for the Portal's "Deploy to Azure" button, not a
   style choice).
3. Tag (`aks-stack-vX.Y.Z`) and push the tag.
4. Cut a GitHub release from that tag, **`--latest=false`**, with `azuredeploy.json` also attached
   as a release asset (used by the CLI path, which has no CORS constraint) and a zip of this whole
   `omnigateaksstack/` directory.
5. Update `deploy-azure.html` on the docs site: the "Deploy to Azure" button and
   `createUIDefinitionUri` must both point at
   `raw.githubusercontent.com/thinkingsense-ai/Docker/<tag>/resource-manager/omnigateaksstack/{azuredeploy.json,createUiDefinition.json}`
   — **not** a `releases/download/...` URL, which fails in the Portal with a CORS error (confirmed
   live — see "What's here"). The CLI snippet can keep using the release-asset URL.

## Verifying the deployment

```bash
./verify.sh <your-rg>
```

Guided, mirrors the exact steps run by hand during this stack's own clean-room validation: fetches
cluster credentials (installing `kubectl` via `az aks install-cli` first if it's missing —
confirmed live that `az aks get-credentials` alone does **not** install it), checks `kubectl get
pods`/`get svc`, waits up to 5 minutes for the LoadBalancer's public IP, then actually `curl`s the
Ask app and checks for a `200` — not just that Kubernetes reports the pod as `Running`, which
doesn't by itself prove the app is answering requests (this distinction mattered for real: a
deployment-script bug once reported a "successful" deploy with the Ask app's login silently
broken — see "Clean-room validated" above).

Or by hand:

```bash
az aks get-credentials --resource-group <your-rg> --name omnigate-aks
kubectl get pods -n default
kubectl get svc omnigate-omnigate-http -n default
```

If `kubectl get svc`'s `EXTERNAL-IP` column isn't `<pending>`, that IP on port 8080 is the Ask
app — `curl -k -o /dev/null -w '%{http_code}\n' https://<that-ip>/` should print `200`.

## Cleanup

```bash
./destroy.sh <your-rg>
```

Lists what's in the resource group, asks you to type `destroy` to confirm, then deletes it.

Unlike the GCP stack (plain Terraform, no single deletable unit — its `destroy.sh` needs a
local-state-reconnect story and a manual per-resource fallback), an ARM deployment — like a
CloudFormation stack or an OCI Resource Manager stack — tracks everything it created as one
resource group, so deleting the resource group tears down everything in one action. That's the
entire teardown story here; `destroy.sh` is a thin confirmation wrapper around:

```bash
az group delete --name <your-rg> --yes --no-wait
```

**This only stays simple and safe if the resource group is dedicated to this stack** — nothing
else in it. `createUiDefinition.json` sets `resourceGroup.allowExisting: false` for the Portal
path — **confirmed live**: a real user tried to target the pre-existing `NetworkWatcherRG` through
the Portal wizard and it refused, forcing "Create new" instead. The CLI path has no such
guardrail either way: `az
deployment group create` can target any resource group you already have, including one you didn't
create for this stack. **Always `az group create` a fresh one first** (see "Deploy via the CLI"
above) — `destroy.sh`/`az group delete` will otherwise happily delete anything else living in
whatever resource group you point it at, which is exactly what would happen if you ran it against,
say, `NetworkWatcherRG` (an Azure-managed resource group some subscriptions have automatically —
deletable, Azure recreates it on demand, but not something this stack should be nuking as a side
effect of tearing itself down).
