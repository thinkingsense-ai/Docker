# omnigategkestack — GCP Terraform + Cloud Shell stack

Deploys OmniGate (NL2SQL gateway) with a seeded Postgres demo backend onto a new GKE cluster. Same
seeded demo as the AWS and OCI stacks: a real supply-chain scenario across `suppliers`,
`inventory`, `procurement` Postgres schemas, registered as three federated backends — see
`helm/omnigate/templates/secrets.yaml`. Try asking: *"List each purchase order whose shipment
status is IN_TRANSIT and whose supplier country is Vietnam, including po_id, sku, quantity
ordered, carrier, eta_date, and current warehouse qty_on_hand for that sku"* (see
`fixtures/supply-chain/README.md` in this repo's root for the expected answer).

![OmniGate on GKE — network architecture](architecture.svg)

Deployers don't need to build or push the OmniGate app image itself — `image_tag` defaults to this
project's own public image, pulled the same way `docker compose up` pulls from a registry.

## Why no schema.yaml, and why Cloud Shell instead of a Console form

The OCI stack gets an actual Console form (dropdowns, password fields, inline validation) for
free from `schema.yaml`, because OCI Resource Manager renders it before running anything. GCP has
no equivalent product that hosts a plain Terraform config behind a native Console form without
first publishing it to GCP Marketplace (a separate producer-onboarding/review process, not
something this repo's release process currently does for the other two clouds either). Google
Cloud's Infrastructure Manager is the closer analog in spirit (hosted state, managed
plan/apply). It doesn't render a comparable form (you type variable names and values), so Cloud
Shell stays the recommended path, and this stack also deploys from Infrastructure Manager (see
[Deploy via Infrastructure Manager](#deploy-via-infrastructure-manager-second-route) below).
`tutorial.md` is this stack's stand-in for
`schema.yaml`: an "Open in Cloud Shell" walkthrough that pre-clones this repo and prompts through
`terraform.tfvars` field by field, same required fields as the OCI wizard, just editor-and-terminal
shaped instead of a form.

## Deploy via Cloud Shell (recommended)

Use the "Open in Cloud Shell" button on the docs site, or manually:

```sh
gcloud auth login
git clone https://github.com/thinkingsense-ai/Docker.git
cd Docker/resource-manager/omnigategkestack
cloudshell_open --repo_url "https://github.com/thinkingsense-ai/Docker" \
  --page "shell" --tutorial "resource-manager/omnigategkestack/tutorial.md"
```

Then just run `./setup.sh` and follow its prompts — it collapses `gcloud config set project`,
enabling APIs, filling in `terraform.tfvars`, and `terraform init && apply` into one guided
script, so this isn't several manual copy-paste steps the way an earlier version of this stack's
tutorial was. See `tutorial.md` for the walkthrough as GCP's Cloud Shell renders it.

## Deploy via the CLI (any machine with Terraform, gcloud, curl, python3, and a JRE)

```bash
gcloud auth login
gcloud auth application-default login
./setup.sh
```

Or drive Terraform directly instead of the guided script:

```bash
cp terraform.tfvars.example terraform.tfvars
# fill in gcp_project_id, omnigate_app_password, omnigate_llm_api_key
terraform init
terraform plan
terraform apply
```

First apply takes 10-15 minutes (GKE cluster creation dominates that).

## Deploy via Infrastructure Manager (second route)

Google's Infrastructure Manager runs this same Terraform for you from a Git source, keeps the
state, and lets you update or delete the deployment from the Console. Source: repository
`https://github.com/thinkingsense-ai/Docker.git`, directory `resource-manager/omnigategkestack`,
Ref a release tag such as `gke-stack-v1.0.24`. Enter the same variables as in `terraform.tfvars`
as keys and values (`gcp_project_id`, `omnigate_llm_api_key` and `omnigate_app_password` are
required).

What Infrastructure Manager's runner needed from this stack (found live, 2026-12-08, gke-stack-v1.0.22):
- **No python3 in the runner.** `password-hash.tf` first failed there with "External Program Lookup Failed". It now runs `hash.sh`, which uses python3 where it exists and `openssl` 3 and `jq` where it does not; both give the same hash for the same salt.
- **No gcloud or kubectl in the runner.** The old delete step, which removed the volume claims with gcloud and kubectl, silently did nothing there and left a 5 GB database disk billing. A Helm post-delete hook inside the cluster (`volumeCleanup.enabled`, turned on by this stack's Terraform) now removes the claims and waits for their disks to go. The Terraform step stays as the fallback for Cloud Shell.

Tested on 2026-12-08 in a scratch project with the `gcloud infra-manager deployments apply` command, from a local copy of the module: deploy (the app answered, the right password signed in, a wrong one was refused), an in-place update (a changed username took effect) and a delete (cluster, network, load balancer and both data disks gone).

**Not tested:** a deployment from the Git tag, a deploy with the ABBA add-ons or workflows on, the Console clicks themselves, and a delete from Cloud Shell with this change.

Know before you use it:
- Infrastructure Manager shows the values you typed, including the password and the Anthropic key, to anyone who can view the deployment in the project. Give that access only to people who may see them.
- The roles used (Config Agent, Compute Admin, Kubernetes Engine Admin, Service Account User) are not a least-privilege set.
- There is no form: wrong or misspelled variable names are only caught when the plan runs.

## Prerequisites in your project

- `container.googleapis.com` and `compute.googleapis.com` enabled (`tutorial.md` step 1 does this
  for you; the CLI path needs it done manually — see the `gcloud services enable` command there).
- A billing account linked to the project. Confirmed live: a project created fresh via Cloud
  Shell's own "pick a project" picker (the `<walkthrough-project-setup>` widget `tutorial.md`
  uses) has no billing account linked by default — `setup.sh`'s billing check catches this and
  stops you, but it's easy to hit on a first attempt. Link one before starting: Console →
  Billing → Link a billing account.
- The project's **Project ID**, not its Project Name — GCP allows these to differ (e.g. name
  "My Project", ID "my-project-42781"), and every `gcloud project=<...>`/Terraform
  `gcp_project_id` value in this stack needs the ID.
- IAM permissions to create a VPC, GKE cluster, node pool, and firewall rules — the deploying
  principal needs broad-ish project access, not just GKE access.
- curl, a JRE, and python3 on whatever machine runs `terraform apply` (for `password-hash.tf`; where python3 is missing, as in Google's Infrastructure Manager runner, `hash.sh` uses `openssl` 3 and `jq` instead) —
  Cloud Shell has all three preinstalled already. On macOS via Homebrew, `brew install openjdk`
  is not enough on its own — it's keg-only and won't be on `PATH` — but `password-hash.tf` already
  falls back to Homebrew's install prefix directly, confirmed live, so no manual PATH/symlink step
  is actually required.

## What's here

- `network.tf` — a single VPC-native subnet + firewall rules (health-check ranges, NodePort-range
  client ingress). No NAT/private nodes — same "simplest thing that works for a getting-started
  demo" posture as the OCI stack, not a production-hardened network.
- `gke.tf` — a zonal GKE cluster (waives the standard cluster management fee, the closest GCP gets
  to OKE's Always-Free-tier `BASIC_CLUSTER`) + a single node pool.
- `password-hash.tf` — computes `OMNIGATE_APP_USERS` server-side during apply, identical approach
  to the OCI stack's file of the same name.
- `helm-release.tf` — installs `helm/omnigate` (OmniGate Deployment + LoadBalancer Services,
  seeded Postgres StatefulSet, ConfigMap, Secret) against the cluster this same apply creates.
- `helm/omnigate/` — this stack's own copy of the Helm chart, adapted from the OCI chart: GKE's
  default `standard-rwo` StorageClass instead of `oci-bv`, no cloud-specific LoadBalancer
  annotation (GKE's default `type: LoadBalancer` is already an L4 passthrough NLB, unlike OCI's
  classic-LB default), same seeded three-schema demo, same required app-login/API-key pattern.
- `setup.sh` — guided setup: prompts for project/region/login/API key, enables APIs, writes
  `terraform.tfvars`, runs `terraform init && apply`. Collapses what used to be five separate
  manual tutorial steps into one script — see "Why no schema.yaml" above for why GCP needed this
  in a way AWS/OCI's Console-form-driven wizards didn't. Also installs `terraform` itself if
  needed: confirmed live, Cloud Shell can have a `terraform` on PATH that's actually just Debian's
  "here's how to apt install this" advisory stub (exits 0, so a naive `command -v` check misses
  it entirely) — `setup.sh` checks the real output of `terraform version`, not just PATH
  presence, and installs the real thing via apt when running in Cloud Shell (`CLOUD_SHELL=true`).
  It also checks the Anthropic API key before provisioning anything (`GET /v1/models`, no tokens
  spent): an invalid/expired/revoked key (HTTP 401/403) is rejected up front with a re-enter
  prompt instead of surfacing 15 minutes later as an Ask app that can't answer. A network or API
  hiccup only warns and continues, so it never blocks a good key. The key can also be changed
  later, live, in the Admin console under **Models** (`/admin/llm-settings`).
- `destroy.sh` — guided teardown, the reverse of `setup.sh`: `terraform destroy` when this
  directory has real state, a confirm-gated fallback to deleting the known resources directly by
  name (see "Cleanup" below) when it doesn't.
- `tutorial.md` — the Cloud Shell walkthrough that runs `setup.sh`; this stack's stand-in for the
  OCI stack's `schema.yaml`-driven Console form (see above).

## Image

`us-docker.pkg.dev/thinkingsense/omnigate/omnigate` is live and public
(`roles/artifactregistry.reader` granted to `allUsers`). It's **arm64-only** (no amd64 manifest —
confirmed with `docker manifest inspect`), same as the AWS stack's own Graviton/arm64 image — see
the node-sizing note below for why that's not incidental.

**No `:latest` tag** — deliberately removed. `image_tag` defaults to a pinned release (`v0.10.5` as
of this writing; check `variables.tf` for the current default), built straight from that GitHub
release's own published `omnigate.jar`/`web-dist.tar.gz` assets via
`Docker/free-edition/Dockerfile` (`docker build --build-arg OMNIGATE_RELEASE_TAG=vX.Y.Z`), not
from a local Maven build of whatever the `Server` checkout happens to have at build time. List
what's actually published before assuming a tag exists:

```bash
gcloud artifacts docker tags list us-docker.pkg.dev/thinkingsense/omnigate/omnigate --project=thinkingsense
```

## Clean-room validated on a real GCP project

Deployed successfully end to end, both from a local macOS terminal and from Cloud Shell, against
the `thinkingsense` project — VPC, firewall rules, zonal GKE cluster, node pool, and the
`helm_release` all came up clean. Several real, live-confirmed findings along the way, all already
fixed in this stack (not hypothetical caveats — actually hit):

- **Node architecture must match the image's.** The first apply used an `e2-standard-2` (amd64)
  node pool against the arm64-only published image and every pod failed
  `ErrImagePull: no match for platform in manifest`. Fixed by defaulting `node_machine_type` to
  `t2a-standard-2` (Ampere/arm64) — the same reason the AWS stack deliberately runs Graviton
  nodes instead of a default x86 node group (see `omnigateeksstack/README.md`). If you ever swap
  in an amd64 image, swap the machine type back to an `e2-*`/`n2-*` shape too.
- **`gke-gcloud-auth-plugin` isn't on `PATH` after a Homebrew `gcloud` install**, even after
  `gcloud components install gke-gcloud-auth-plugin` — the binary lands in
  `/opt/homebrew/share/google-cloud-sdk/bin`, which Homebrew's cask doesn't add to `PATH` itself.
  `kubectl` fails with "executable gke-gcloud-auth-plugin not found" until that directory is
  added. Worth calling out here since it isn't a `terraform apply` failure — it only bites you
  once you go to actually use the cluster afterward.
- **Cloud Shell can have a `terraform` on `PATH` that isn't actually installed** — running it just
  prints Debian's "here's how to apt install this" advisory and exits `0`, so a naive
  `command -v terraform` check misses it entirely and every terraform command downstream silently
  no-ops while `setup.sh` sails on to a misleading "== Done ==" with nothing actually deployed.
  `setup.sh` now checks the real output of `terraform version` and auto-installs the real thing
  via apt when running in Cloud Shell.
- **Terraform needs its own separate credentials in Cloud Shell.** `gcloud` commands (billing
  check, enabling APIs) all work off the regular `gcloud auth login` session, but Terraform's
  `google` provider needs Application Default Credentials (ADC) — a different credential store
  that Cloud Shell, unlike a real Compute Engine VM, does not provision automatically. Without it,
  the very first resource fails with `oauth2/google: invalid token JSON from metadata: EOF`.
  `setup.sh` now checks for this and runs `gcloud auth application-default login` itself if needed.

The zonal-cluster-fee-waiver claim and the `standard-rwo` StorageClass both worked as expected
(PVCs for both the `omnigate` data volume and Postgres bound and mounted with no issues).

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
supply-chain data; changing the value on an existing release does not reseed). Choose them with `-var demo_dataset=bom` (or `treasury`) on `terraform apply`, or at the chart level (`--set demoDataset=bom` or `treasury`). Both pull an embedding model, so the cluster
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

`demo_dataset=all-packs` (a Terraform variable, `terraform apply -var demo_dataset=all-packs`, or the chart value `demoDataset`; it is not on the deploy form) loads every pack together: supply chain, manufacturing, IT & operational risk, the Smithsonian Open Access sample, BOM / sourcing and Treasury. The Ask app shows them as a pack picker (5 + 6 + 12 + 5 + 24 + 24 = 76 trusted questions, `files/demo-questions-all-packs.json`, the same set as `demos/all-packs/`).

- **Three data sources.** The free edition allows three, so each kind is one source with its schemas discovered inside it (`OMNIGATE_FEDERATION_AUTO_DISCOVER_SCHEMAS`): `pg` (Postgres: `suppliers`, `inventory`, `procurement`, `risk`, `smithsonian`, `bom`, `treasury`), `mdb` (MariaDB: `security`, `erp`) and `files` (the museum directory, a CSV in an in-cluster SeaweedFS bucket). Tables are addressed `connector.schema.table`; the CSV is `files.museums`. There are no schema routing rules in this mode (they would rewrite the schema part to the source name).
- **What is added.** A SeaweedFS Deployment with a small volume, a one-off Job that loads the Smithsonian sample and the CSV, and an embedding Deployment (below). The MariaDB StatefulSet is the one `it-risk` uses.
- **Smithsonian data is downloaded.** The 5.4 MB sample is too large for a ConfigMap, so the loader fetches it from a pinned commit of this public repository and refuses a file whose SHA-256 differs (`packs.smithsonianDataUrl` / `smithsonianDataSha256`, changed together). The cluster therefore needs outbound access to `raw.githubusercontent.com`. The app's pods wait for the loader before starting.
- **An embedding model runs next to the app.** The app image carries none, and without one the question bank cannot match a new question to an approved one by meaning (so the approved questions would not be served, and two of the Smithsonian ones would be refused as "I don't have data about..."). `<release>-packs-embed` runs the official llama.cpp server (build b10795, pinned by digest) with nomic-embed-text-v1.5 (Apache-2.0, 84 MB), downloaded from Hugging Face on every start and checked against its SHA-256, so the cluster also needs outbound access to `huggingface.co`. Newer llama.cpp server builds answer "does not support embeddings" for this model, and the server needs `-b 2048 -ub 2048` or it rejects the longer schema descriptions.
- **The 28-question set was checked here; the 76-question set was not.** On a live GKE cluster (one `t2a-standard-2` node, the default; the node ran at about 80% CPU) the original 28 questions returned rows from the question bank in one to eight seconds, the Smithsonian vocabulary build ran against the in-cluster embedding model, and an in-place `helm upgrade` left it healthy (the loader reports "already loaded"). The 76-question set (BOM and Treasury added) was checked on the container setup, on a live EKS deployment and, partly, on AKS, not yet on GKE. The rules the questions follow are in `demos/all-packs/README.md` (for example, across two sources write `CURRENT_DATE - INTERVAL '365' DAY`, not `CURRENT_DATE - 365`).
- **No row filters.** The compose demo hides non-CC0 Smithsonian records from a "public" login with an access policy. The cloud stacks have one generated login, and every record in this sample is CC0, so no policy is installed.
- **Not reseeded.** As for `it-risk`, choose it on a fresh install. Free-form questions are a different matter: see thinkingsense-ai/Server#43.

## Trusted demo questions

After install the stack approves five trusted questions for the seeded supply-chain data (and six about the parts and quotes data below) (`helm/omnigate/files/demo-questions.json`; in the EKS stack under `helm-deployer-lambda/omnigate-chart/files/`), so the Ask app's first screen shows questions that data can answer. Without them the app shows generic examples (sales by region, top products by revenue) that the supply-chain schema cannot answer. A post-install Helm hook Job does it through the admin API using the admin login; it skips questions already present and never fails the deploy.

## Network policy

The chart adds a `NetworkPolicy` that lets only the app's pods open a connection to the demo Postgres (port 5432), so another workload in the cluster
cannot try the database logins. The app's own port is left open, because the load balancer and its clients come from any address (use "allowed client
addresses" to narrow that), and there is no egress rule. Set `networkPolicy.enabled=false` in the chart values to leave it out; add your own
`NetworkPolicy` if something else (a BI tool in another pod, say) must reach the database, since policies add up.

**Kubernetes accepts these objects on every cluster, but only enforces them where the network plugin does.** This stack's GKE cluster uses a VPC-native cluster without GKE Dataplane V2 or the Calico add-on, which does not enforce `NetworkPolicy`. Dataplane V2 (`datapath_provider = "ADVANCED_DATAPATH"`) enforces it; the stack does not set it.
So today the policy is in place but does nothing on a stack created from this template. Enforcement is a cluster setting, not something the chart can turn on.

Tested on a local k3s cluster (which enforces policies) with the real chart: the app's init containers and pod reached Postgres; a pod without the app's
labels, and a pod in another namespace wearing the app's labels, could not; with the policy deleted the unlabelled pod could. A newly started pod can be
refused for a few seconds before the plugin learns its labels, which the app's retrying init containers ride out. Not tested on GKE.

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
console** (`/admin`), the admin API (`/api/query` and the rest) and the `/mcp` endpoint need the **admin login** (`omnigate_admin_username / omnigate_admin_password / omnigate_admin_api_token`;
default user `admin`, and a blank password means the Ask-app password). Earlier versions left these open to anyone who
could reach the load balancer; redeploying an older stack with this version turns the requirement on. Scripts send the admin API
token as `Authorization: Bearer <token>`.

Since app v0.10.5 the Ask app's agent endpoint (`/mcp/agent`) needs the admin API token like the rest of the admin surface. On v0.10.4 and earlier it answered without a login, so keep the address restriction below set on any stack still running those. To limit who can connect, set `allowed_client_cidrs` to your address or network. Blank = open to the internet, which suits a first try-out.

## ABBA (optional)

**Install ABBA for IT Risk beside the Ask app** (variable `install_abba`, default false) adds ABBA for IT Risk, a second front end for risk management, with its own load balancer address and the same sign-in, plus the IT-risk investigation data (schemas `rca`, `estate`, `register`), the embedding model and Workspaces. It needs about 1 GiB more memory than the Ask app alone, so use nodes with 8 GiB or more. `abba_workflows` (default false) is for the commercial edition only. `abba_feed` (default false) adds a small pod that reads 12 public news and advisory feeds every 30 minutes and shows the matching stories on the Watch screen: headlines and links only, no article text; it needs the public internet, and the publishers' reuse terms have not been reviewed, so the choice is yours. Details and limits: `abba/chart/README.md` in the repository; check a deployment with `scripts/verify-abba.sh`.

## Publishing a release (maintainers)

> **Update (v0.10.8, Docker #72):** the stacks no longer download the app's `omnigate.jar` to hash the login passwords (the hash is
> now computed in the stack itself with a salt that stays the same between applies), so a stack release that becomes "latest" no longer
> breaks a deploy. Keep passing `--latest=false` for stack tags anyway: the app release should stay the repository's Latest.

Follow the same infra-stack release process as the AWS/OCI stacks (see this repo root's
`CLAUDE.md`): tag as `gke-stack-vX.Y.Z`, and **always pass `--latest=false`** to
`gh release create`/`gh release edit` for this tag — this repo's app releases (`vX.Y.Z`) and
infra-stack releases (`eks-stack-v*`, `oke-stack-v*`, and now `gke-stack-v*`) share one GitHub
Releases list, and `password-hash.tf` resolves the app's `omnigate.jar` asset via
`/releases/latest`, exactly like the OCI stack's `password-hash.tf` does. Then update the
`gke-stack-vX.Y.Z` reference and the "Open in Cloud Shell" button on the docs site's (planned)
`deploy-gcp.html` to match.

## Reconnecting to an existing deployment (Cloud Shell)

If you come back later to check on or change a deployment you made via Cloud Shell, **don't click
the "Open in Google Cloud Shell" button again** — it clones fresh every time
(`cloudshell_open --force_new_clone`), landing you in a brand new `~/cloudshell_open/Docker-N`
directory with no `terraform.tfvars` and no `terraform.tfstate` (both are gitignored, never part
of the repo), even though your actual deployment and its state are sitting untouched in the
earlier clone you ran `setup.sh` from.

This isn't state actually being lost — Cloud Shell's home directory persists across sessions (only
the underlying VM is ephemeral; `$HOME` is on a small persistent disk tied to your account). Find
your way back to it instead:

```bash
# From a fresh Cloud Shell session (console.cloud.google.com, click the >_ icon):
ls ~/cloudshell_open/
```

Each `Docker-N` there is a separate clone from a separate deploy attempt. Open each one's
`resource-manager/omnigategkestack/terraform.tfstate` (or just try `terraform show` in each) until
you find the one with real resources in it — that's the clone with your actual deployment's state.
`cd` into it and `terraform plan`/`apply`/`destroy`/`output` all work again immediately from there,
same as if you'd never left.

If you can't find it at all (deleted the clone, reset your Cloud Shell disk, moved machines), state
is genuinely gone — fall back to the manual `gcloud` cleanup commands in "Cleanup" below, which
don't need Terraform state at all.

## Verifying the deployment

Unlike a CloudFormation stack (which has an Outputs tab) or an OCI Resource Manager stack (which
has an Outputs group), there's no single GCP object representing "this deployment" you can check
in one place — verification means checking the actual cluster/pods/LoadBalancer directly. Works
from any authenticated `gcloud`/`kubectl` session, Cloud Shell or your own terminal alike:

```bash
# Does the cluster exist and is it healthy?
gcloud container clusters list --project=<your-project-id>

# Point kubectl at it
gcloud container clusters get-credentials omnigate-gke --zone us-central1-a --project=<your-project-id>

# Are the pods actually running, and does the LoadBalancer have a public IP yet?
kubectl get pods -n default
kubectl get svc omnigate-omnigate-http -n default
```

If `kubectl get svc`'s `EXTERNAL-IP` column isn't `<pending>`, that IP on port 8080 is the Ask app
— `curl -k -o /dev/null -w '%{http_code}\n' https://<that-ip>/` should print `200`.

## Cleanup

**There's no "delete stack" button or single delete command here, unlike the AWS/OCI stacks.**
CloudFormation and OCI Resource Manager each track their stack as one resource, so deleting it
tears down everything the stack created in one action. This stack is plain Terraform: the closest
equivalent is `terraform destroy`, and it only works if you run it from the exact same working
directory/clone that still has the matching `terraform.tfstate` — Terraform's local state file is
what actually tells it what exists to destroy.

```bash
./destroy.sh
```

Mirrors `setup.sh`: if this directory has real Terraform state, it runs `terraform destroy`
directly (same terraform-install and Application Default Credentials handling as `setup.sh`, so
it works standalone even if you're tearing down from a different Cloud Shell session than the one
that deployed). If there's no usable state here — see "Reconnecting to an existing deployment"
above before assuming it's really gone — it offers to fall back to deleting the known resources
directly by name instead, with an explicit `destroy` confirmation prompt before touching anything.
That fallback deletes, in this order (cluster before network — its nodes live inside the subnet;
firewall rules and subnet before the network itself, since a VPC can't be deleted while anything
still references it):

```bash
gcloud container clusters delete omnigate-gke --zone <region>-a --project=<your-project-id> --quiet
gcloud compute firewall-rules delete omnigate-gke-allow-internal omnigate-gke-allow-health-check omnigate-gke-allow-client-ingress --project=<your-project-id> --quiet
gcloud compute networks subnets delete omnigate-gke-nodes --region=<region> --project=<your-project-id> --quiet
gcloud compute networks delete omnigate-gke --project=<your-project-id> --quiet
```

**Both paths also sweep for orphaned Persistent Disks** — confirmed live, 7 unattached disks
(26GB, still billing) were found sitting in the project well after both a real `terraform destroy`
and this script's own manual fallback had already run, accumulated across this stack's own
deploy/teardown testing cycles. Root cause: the Postgres and OmniGate data volumes are Kubernetes
PVCs the Helm chart creates *inside* the cluster — `helm_release` only installs the chart,
Terraform has no visibility into what the chart's own templates provision at runtime, so nothing
above this point ever deletes the GCE disks backing them. `destroy.sh` deletes any disk GKE's CSI
driver labeled `reclaim-policy-gke-io` whose description names this stack's two claims as a final step in
both paths — that label survives independently of whether the cluster itself still exists. To
check by hand. (`terraform destroy` itself now deletes the claims and waits for their disks before the cluster goes, via the `cleanup_pvcs` step in `helm-release.tf`, the same approach as the OCI stack; the sweep above is the backstop for a destroy that failed part-way.)

```bash
gcloud compute disks list --project=<your-project-id> --filter="labels.reclaim-policy-gke-io:* AND -users:*"
```

Either path leaves the Artifact Registry repo and image alone — those aren't part of this
Terraform config (see "Image" above), so neither `terraform destroy` nor `destroy.sh`'s fallback
touch them. Delete that separately if you actually want it gone:

```bash
gcloud artifacts repositories delete omnigate --location=us --project=<your-project-id> --quiet
```
