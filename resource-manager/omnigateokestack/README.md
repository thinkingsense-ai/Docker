# omnigateokestack — OCI Resource Manager stack

Deploys OmniGate (NL2SQL gateway) with a seeded Postgres demo backend onto a new Oracle
Kubernetes Engine cluster, sized to fit inside the Always Free tier (1 node, VM.Standard.A1.Flex,
2 OCPU / 12GB).

The seeded demo is a real, small supply-chain scenario across four Postgres schemas
(`suppliers`, `inventory`, `procurement`, `logistics`, registered as three federated backends --
see `helm/omnigate/templates/secrets.yaml`), not a single flat table -- this genuinely exercises
cross-backend federation, not just NL2SQL against one table. Try asking: *"List each purchase
order whose shipment status is IN_TRANSIT and whose supplier country is Vietnam, including
po_id, sku, quantity ordered, carrier, eta_date, and current warehouse qty_on_hand for that
sku"* (see `fixtures/supply-chain/README.md` in this repo's root for the expected answer).

![OmniGate on OKE — network architecture](architecture.svg)

OKE is the only stack today with a real, working path to more than one `omnigate` replica: set
`omnigate_replica_count` above 1 and fill in the config-database fields (moves admin-set config
off the per-pod volume and into a shared Postgres every replica reads/writes — see
`helm/omnigate/values.yaml`'s `configDb` block). The AWS/GCP/Azure stacks all hardcode 1 replica.

Deployers don't need to build or push anything — `image_repository` defaults to this project's
own public OCIR repo, and `image_tag` to a specific pinned free-edition release (`v0.10.5`, not
`latest` -- see that variable's own description for why), so the stack pulls a pre-built image
the same way `docker compose up` pulls from a registry.

## Deploy via the OCI Console

1. **Developer Services → Resource Manager → Stacks → Create Stack**
2. Upload this directory as a zip (working directory: `omnigateokestack`), or use a hosted zip
   URL with the `?zipUrl=` "Deploy to Oracle Cloud" pattern.
3. Follow the wizard (driven by `schema.yaml`): compartment, region, an Ask-app login (see
   `omnigate_app_password` -- plain text, hashed automatically during Apply), and an Anthropic
   API key -- required, since a stack applied without one deploys fine but can't answer any
   question. Get a free key from [console.anthropic.com](https://console.anthropic.com) before
   you start. You can also change it later, live, in the app's Admin console under **Models** (`/admin/llm-settings`).
4. **Terraform Actions → Apply**. Takes ~12-15 minutes (cluster ~8 min, node pool ~3 min, Helm
   release the rest).
5. Once it succeeds, the stack's **Outputs** tab has `ask_app_url` and `kubeconfig_command`.
   `ask_app_url` polls for the LoadBalancer's public IP for up to 3 minutes during Apply, so it's
   usually already correct -- but OCI's LB IP assignment is asynchronous, so on a slow provision
   it can still come back as `<pending-lb-ip>`. If so, run this in **Cloud Shell** (which already
   has `oci`, `kubectl`, and `jq`) using the `cluster_id` and `region` from the same Outputs tab:
   ```bash
   oci ce cluster create-kubeconfig --cluster-id <cluster_id> --region <region> --file $HOME/.kube/config --token-version 2.0.0 && \
   for i in $(seq 1 30); do
     IP=$(kubectl get svc omnigate-omnigate-http -n default -o json 2>/dev/null | jq -r '.status.loadBalancer.ingress[]?.ip' | grep -Ev '^(10\.|172\.(1[6-9]|2[0-9]|3[0-1])\.|192\.168\.)' | head -1)
     [ -n "$IP" ] && echo "Ask app URL: https://$IP/" && break
     sleep 10
   done
   ```
   The `grep -Ev` matters: the Service's `status.loadBalancer.ingress` list can carry both a
   private and a public IP, and picking the wrong one silently gives an unreachable URL.

## Deploy via the CLI

```bash
oci resource-manager stack create \
  --compartment-id <tenancy-or-compartment-ocid> \
  --config-source resource-manager/omnigateokestack \
  --display-name omnigateokestack \
  --variables '{"compartment_ocid":"<ocid>","region":"<region>","omnigate_app_password":"<plain-text-password>","omnigate_llm_api_key":"<anthropic-api-key>"}'
```

Then `oci resource-manager job create-apply-job --stack-id <id> --execution-plan-strategy AUTO_APPROVED`.

## Signing in (admin console and API)

There are two separate logins:

- **Ask app** (the page business users open): the username and password you set in the wizard.
- **Admin console** (`/admin`, where you add Ask-app users and change settings): the **Admin console username**
  (default `admin`) and **Admin console password**. If you leave the password blank it is the same as the Ask-app
  password; set a different one if you will share the Ask-app login with other people, because otherwise it also opens the admin console.

The admin console, the admin API (`/api/query` and the rest) and the `/mcp` endpoint all require a login, so they are not open to
anyone who can reach the load balancer's address. (Earlier stack versions left them open; re-applying an older stack with this
version turns the requirement on.) Scripts that call the API need an **Admin API token** (`omnigate_admin_api_token`, any long
random string) sent as `Authorization: Bearer <token>`. Single sign-on, if you set it up, signs in the same admin console.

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

For internal testing, `scripts/enable-https-oke.sh --stack-id <stack ocid>` swaps the automatic certificate for one from a local test CA
(`scripts/lib/local-ca.sh`, kept in `~/.thinkingsense-ca`); trust that CA once on your Mac and the padlock is clean.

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
supply-chain data; changing the value on an existing release does not reseed). Choose them with **Demo data** in the Resource Manager form ("Demo dataset" section) or `-var demo_dataset=bom`, or at the chart level (`--set demoDataset=bom` or `treasury`). Both pull an embedding model, so the cluster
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

Choosing **Demo data** = `all-packs` in the Resource Manager form ("Demo dataset" section; `all-packs` is the default), or `-var demo_dataset=all-packs` on the CLI, loads every pack together: supply chain, manufacturing, IT & operational risk, the Smithsonian Open Access sample, BOM / sourcing and Treasury. The Ask app shows them as a pack picker (5 + 6 + 12 + 5 + 24 + 24 = 76 trusted questions, `files/demo-questions-all-packs.json`, the same set as `demos/all-packs/`).

- **Three data sources.** The free edition allows three, so each kind is one source with its schemas discovered inside it (`OMNIGATE_FEDERATION_AUTO_DISCOVER_SCHEMAS`): `pg` (Postgres: `suppliers`, `inventory`, `procurement`, `risk`, `smithsonian`, `bom`, `treasury`), `mdb` (MariaDB: `security`, `erp`) and `files` (the museum directory, a CSV in an in-cluster SeaweedFS bucket). Tables are addressed `connector.schema.table`; the CSV is `files.museums`. There are no schema routing rules in this mode (they would rewrite the schema part to the source name).
- **What is added.** A SeaweedFS Deployment with a small volume, a one-off Job that loads the Smithsonian sample and the CSV, and an embedding Deployment (below). The MariaDB StatefulSet is the one `it-risk` uses.
- **Smithsonian data is downloaded.** The 5.4 MB sample is too large for a ConfigMap, so the loader fetches it from a pinned commit of this public repository and refuses a file whose SHA-256 differs (`packs.smithsonianDataUrl` / `smithsonianDataSha256`, changed together). The cluster therefore needs outbound access to `raw.githubusercontent.com`. The app's pods wait for the loader before starting.
- **An embedding model runs next to the app.** The app image carries none, and without one the question bank cannot match a new question to an approved one by meaning (so the approved questions would not be served, and two of the Smithsonian ones would be refused as "I don't have data about..."). `<release>-packs-embed` runs the official llama.cpp server (build b10795, pinned by digest) with nomic-embed-text-v1.5 (Apache-2.0, 84 MB), downloaded from Hugging Face on every start and checked against its SHA-256, so the cluster also needs outbound access to `huggingface.co`. Newer llama.cpp server builds answer "does not support embeddings" for this model, and the server needs `-b 2048 -ub 2048` or it rejects the longer schema descriptions.
- **The 76-question set was checked locally and on AWS and Azure, not yet here.** The 76 questions and this chart configuration were checked on the container setup, on a live EKS deployment (all 76 answered from the question bank) and, partly, on AKS (all 76 indexed, six packs in the picker). The OKE stack shares the same templates, but it has not been deployed with this option yet; treat it as a draft until it has. The rules the questions follow are in `demos/all-packs/README.md` (for example, across two sources write `CURRENT_DATE - INTERVAL '365' DAY`, not `CURRENT_DATE - 365`).
- **Size.** It adds about 0.35 vCPU and 0.75 GiB of requests (the embedding model and MariaDB) on top of the default demo. On GKE's 2 vCPU / 8 GB node the whole stack ran at about 80% CPU: check the node size (the default A1 node shape).
- **No row filters.** The compose demo hides non-CC0 Smithsonian records from a "public" login with an access policy. The cloud stacks have one generated login, and every record in this sample is CC0, so no policy is installed.
- **Not reseeded.** Choose it on a fresh install; changing it on an existing deployment does not switch the data. Free-form questions are a different matter: see thinkingsense-ai/Server#43.

## Trusted demo questions

After install the stack approves five trusted questions for the seeded supply-chain data (and six about the parts and quotes data below) (`helm/omnigate/files/demo-questions.json`), so the
Ask app's first screen shows questions that data can answer. Without them the app shows generic examples (sales by region, top products by
revenue) that the supply-chain schema cannot answer. A post-install Job does it through the admin API using the admin login; it skips questions
already present and never fails the deploy. To change the list, edit the JSON file.

## Network policy

The chart adds a `NetworkPolicy` that lets only the app's pods open a connection to the demo Postgres (port 5432), so another workload in the cluster
cannot try the database logins. The optional TPC-H object store (`tpch-s3`) is restricted the same way, to the app and the loader. The app's own port is left open, because the load balancer and its clients come from any address (use "allowed client
addresses" to narrow that), and there is no egress rule. Set `networkPolicy.enabled=false` in the chart values to leave it out; add your own
`NetworkPolicy` if something else (a BI tool in another pod, say) must reach the database, since policies add up.

**Kubernetes accepts these objects on every cluster, but only enforces them where the network plugin does.** This stack's OKE cluster uses a flannel overlay network, which does not enforce `NetworkPolicy`. Calico can be installed on top for enforcement (Oracle documents this); the stack does not install it.
So today the policy is in place but does nothing on a stack created from this template. Enforcement is a cluster setting, not something the chart can turn on.

Tested on a local k3s cluster (which enforces policies) with the real chart: the app's init containers and pod reached Postgres; a pod without the app's
labels, and a pod in another namespace wearing the app's labels, could not; with the policy deleted the unlabelled pod could. A newly started pod can be
refused for a few seconds before the plugin learns its labels, which the app's retrying init containers ride out. Not tested on OKE.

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
  that Secret to match (upgrades read the stored value back, they do not replace it). With the optional TPC-H demo on, its backends connect as the superuser, so in that case the app pod does hold this password.

## Optional TPC-H demo dataset

Set **Load the TPC-H demo dataset** (`enable_tpch_demo`) to add a realistic-size dataset on top of the
supply-chain demo: LINEITEM as Parquet in an in-cluster S3-compatible store (SeaweedFS), and the other
seven TPC-H tables in a `tpch` database in the existing Postgres. Any question that joins them is a real
cross-backend federated join, and above `OMNIGATE_PARALLEL_JOIN_MIN_ROWS` (10,000 rows) it is eligible for
the parallel join, which on a clustered deployment can be shared across replicas.

- **Commercial edition only.** It adds two backends (five in total) and the free edition allows three. In the wizard the option appears once a commercial licence is entered, and Apply refuses it early on a free deployment.
- **First deploy is slower.** A one-shot Job generates the data (DuckDB's real `tpch` generator) and loads it;
  the OmniGate pods wait for it to finish. Scale factor 1 is about 1GB (6M lineitem rows, 1.5M orders) and takes
  several minutes; 0.1 is a quick smoke-test size. Re-running or upgrading is a no-op once the data is present.
- **Sizing.** The dimension tables are well under 1GB, so the default 5GB Postgres volume is enough at scale factor 1.
- **The S3 store has no authentication.** It is ClusterIP-only and holds generated data; do not reuse the pattern for real data.
- The store is SeaweedFS because MinIO no longer publishes free container images. The loader is the same one as
  `addons/tpch-demo/loader`, copied into `helm/omnigate/files/tpch/` (keep the two in sync).

## Maintainer notes: two Terraform gotchas

- **Chart edits are detected by a content hash.** `helm-release.tf` passes `chartContentHash` (a SHA-1 of every file under
  `helm/omnigate/`), so editing a template or `values.yaml` makes `terraform apply` upgrade the release even when
  `Chart.yaml`'s `version` stays `0.1.0`. You no longer need to bump the chart version for that.
- **`oci_core_security_list.nodes` ignores rule changes.** It has `lifecycle { ignore_changes = [ingress_security_rules] }`
  because OKE's cloud-controller-manager adds and removes its own per-NodePort rules on that list. The consequence is that
  an edit to its `ingress_security_rules` in Terraform is never applied by a later `apply`. Put any rule you manage in the
  dedicated load-balancer security list in `network.tf` (it has no such block), or change the node list by hand.
- **The helm provider is capped below 2.17** (see `versions.tf`) because 2.17.x crashed intermittently.

## ABBA (optional)

**Install ABBA for IT Risk beside the Ask app** (variable `install_abba` (the old name `install_agency` still works for one release), default false; a checkbox in the Resource Manager form) adds ABBA for IT Risk, a second front end for risk management, with its own network load balancer address and the same sign-in, plus the IT-risk investigation data (schemas `rca`, `estate`, `register`), the embedding model and Workspaces. It needs about 1 GiB more memory than the Ask app alone, so use nodes with 8 GiB or more. `abba_workflows` (default false) is for the commercial edition only. `abba_feed` (default false) adds a small pod that reads 12 public news and advisory feeds every 30 minutes and shows the matching stories on the Watch screen: headlines and links only, no article text; it needs the public internet, and the publishers' reuse terms have not been reviewed, so the choice is yours. Details and limits: `agency/chart/README.md` in the repository; check a deployment with `scripts/verify-agency.sh`.

## Publishing a release (maintainers)

> **Update (v0.10.8, Docker #72):** the stacks no longer download the app's `omnigate.jar` to hash the login passwords (the hash is
> now computed in the stack itself with a salt that stays the same between applies), so a stack release that becomes "latest" no longer
> breaks a deploy. Keep passing `--latest=false` for stack tags anyway: the app release should stay the repository's Latest.

Cut a GitHub release zip of this directory (tag `oke-stack-vX.Y.Z`), then update the
`oke-stack-vX.Y.Z` / `omnigateokestack-vX.Y.Z.zip` references in `deploy-oci.html` (the
`zipUrl=` Launch link, the "Download the zip" link, and the CLI snippet's `--config-source`) on
the docs site to match.

**Always pass `--latest=false` to `gh release create`/`gh release edit` for infra-stack tags**
(`eks-stack-v*`, `oke-stack-v*`) -- confirmed live: this repo's app releases (`vX.Y.Z`, e.g.
`v0.6.0`) and infra-stack releases share one GitHub Releases list, and `password-hash.tf`
resolves the app's `omnigate.jar` asset (used to hash `omnigate_app_password` during Apply) via
the GitHub API's `/releases/latest`, which is just whichever release was published most recently
(unless overridden). Publishing an infra-stack release without `--latest=false` silently makes
it "latest" instead of the real app release, breaking `/releases/latest` for every deploy until
fixed -- this broke a companion EKS-stack clean-room validation with "omnigate.jar asset not
found on latest GitHub release". If this happens again, the fix is `gh release edit vX.Y.Z
--repo thinkingsense-ai/Docker --latest` on the real app release to re-point `/releases/latest`
at it.

## Going multi-node (high availability / horizontal scale)

By default this stack deploys exactly ONE OmniGate pod (behind a real OCI Network Load Balancer
already, so the LB side of "multi-node" is already there — see `helm/omnigate/templates/
omnigate.yaml`'s own comment on why an NLB, not the classic L7 LB, is required for the Ask app's
streaming responses). Running more than one OmniGate replica for real HA/throughput needs ONE
more thing: OmniGate's own admin-editable config (data sources, groups, LLM settings — anything
an admin changes live from the console) has to move out of each pod's own local, single-attach
disk and into a real, shared Postgres database every replica reads from — otherwise a second
replica can't even start (it can't mount the first pod's own volume).

**Via the OCI Console wizard**: fill in the new **"High Availability (optional)"** group —
**OmniGate replicas** (2–4, matching the node-count cap this stack's Always-Free sizing allows),
and a real, separately-provisioned Postgres for **Shared config database URL/username/password**
(e.g. an OCI Autonomous Database or Base Database instance you've already created — NOT the
seeded demo Postgres this stack also creates, which stays a single, non-HA pod either way and is
only ever used for the supply-chain demo data, never for OmniGate's own config). Leave these
blank for the default single-replica behavior.

With two or more replicas the chart also prefers to place them on different nodes and adds a PodDisruptionBudget (at most one replica down at a
time), so a node drain or node-pool upgrade keeps the app up; see [UPGRADING.md](https://github.com/thinkingsense-ai/Docker/blob/main/UPGRADING.md).
Neither is created for a single replica (a budget there would make the node impossible to drain).

**Via the CLI**, add to the `--variables` JSON:

```json
{
  "omnigate_replica_count": 3,
  "omnigate_config_db_url": "jdbc:postgresql://<your-managed-postgres-host>:5432/omnigate_config",
  "omnigate_config_db_user": "<user>",
  "omnigate_config_db_password": "<password>"
}
```

Also raise `node_pool_size` (up to this stack's own cap of 4) so replicas actually spread across
real, separate worker nodes rather than all landing on the one default node — a single node's own
failure would otherwise still take every replica down with it.

**What to expect (verified on OCI, commercial image v0.10.4 and v0.10.5, 2 replicas on 2 nodes, Oracle Autonomous Database as the shared config
store, with `omnigate_config_db_adb_ocid` set so the stack opens the database to the worker nodes):**

- **Multi-node needs the commercial image.** On the free image the extra replica logs a warning and runs single-node. Switch first
  (see `COMMERCIAL.md`), then add replicas.
- **Your existing configuration does not move to the shared database.** The single-node setup keeps users and admin-edited settings
  on the pod's local volume; with a shared database the replicas read whatever that database already holds. Business users you added
  before the move are not carried over (verified). Set the shared database up first, then create users and edit settings, or re-enter them.
  Data sources defined by the stack itself (the demo and TPC-H backends) are unaffected.
- **Business users added on one replica work on all of them.** On v0.10.4 they did not (added through pod 0, unknown to pod 1 until a
  restart). On v0.10.5 a user created through one replica signs in on the other without a restart. One gap remains (Server#20): the
  admin console's user list on the other replica can stay stale, so an admin whose request lands there may not see a user they just added.
- The replicas form one cluster (the log shows "Topology snapshot ... servers=2", `/api/config` reports `clusterNodes: 2`), one pod per node.
  Answers are identical to a single replica (the correctness harness passes on 2).
- A cross-database join can run part of its work on the other replica: 11-18% of the CPU landed on the second replica for a
  join-and-aggregate (`scripts/commercial-harness/measure-distribution.py`), and v0.10.5 runs that join about twice as fast as v0.10.4. Do not size on the assumption that two replicas halve a query.
- Availability: deleting one pod while queries ran returned HTTP 200 for every query through the load balancer, and the pod rejoined
  the cluster in about a minute.

**Real, honest limitation, not glossed over**: this makes the OmniGate APPLICATION layer
horizontally scalable and tolerant of a single pod (or node) failing. It does NOT, by itself,
make your own connected data sources (`OMNIGATE_BACKENDS`) or the shared config Postgres highly
available — that's a property of whatever real database you point those at, same as any other
application. For genuine end-to-end HA, use a real managed/HA Postgres for the shared config
database (and for any production data source), not a single self-hosted instance.

## Prerequisites in your tenancy

Confirmed live while building this stack — worth checking before you apply:

- **1 basic OKE cluster** of quota headroom (`oci ce cluster list` / Console → Governance →
  Limits, Quotas and Usage, service `container-engine`, limit `cluster-count`)
- **1 flexible Network Load Balancer** of quota headroom (service `lbaas`, limit
  `max-nlb-flexible-count`) — leave `expose_wire_protocols` off unless you actually need a second
  one for the DB wire ports, since this stack's default HTTP-only service already needs one
- **Always Free Ampere A1 (VM.Standard.A1.Flex)** allocation for the node pool's default sizing
  (2 OCPU / 12GB)
- **Block storage headroom** (Always Free caps at 200GB total per AD). A leftover 50GB Postgres
  volume from a past deploy that wasn't cleaned up (see below) eats into this same cap.

## If a stack destroy leaves orphaned block volumes behind

`terraform destroy` uninstalls the Helm release first, but `helm uninstall` deliberately leaves
the Postgres StatefulSet's PVC behind (standard Kubernetes data-safety behavior) — and once the
cluster/node pool are destroyed next, the CSI driver that would reclaim the backing block volume
is gone too. `helm-release.tf`'s `null_resource.cleanup_pvcs` handles this automatically (deletes
stray PVCs via `kubectl` while the cluster is still alive, right before node-pool teardown), but
if `kubectl` isn't available in whatever's running `terraform destroy`, or an older release
without this fix was used, the cleanup silently no-ops and the block volume is orphaned for good
— confirmed live: seven abandoned 50GB volumes (350GB) accumulated this way across past test
destroys, exceeding the 200GB Always Free cap and blocking every subsequent deploy's own volume
provisioning ("`vcn-count`"/storage-adjacent `LimitExceeded` errors, or a new Postgres pod stuck
`Pending` on an unschedulable PVC).

To check and clean up: `oci bv volume list --compartment-id <ocid> --availability-domain <ad>
--lifecycle-state AVAILABLE` — anything `AVAILABLE` (not `ATTACHED`) with no corresponding live
cluster is orphaned and safe to `oci bv volume delete --volume-id <id> --force`.

## What's here

- `oke.tf` — VCN, OKE cluster, node pool
- `network.tf` — VCN, subnets, security lists (the LB subnet has its **own** dedicated security
  list — deliberately not sharing `oci_core_security_list.nodes`, which has
  `lifecycle { ignore_changes = [ingress_security_rules] }` to avoid fighting OKE's own
  cloud-controller-manager; sharing it meant Terraform silently never applied new rules there)
- `helm-release.tf` — installs the `helm/omnigate` chart via the `helm` Terraform provider,
  authenticating against the cluster this same apply just created
- `helm/omnigate/` — the Helm chart itself (OmniGate deployment + Service, seeded Postgres
  StatefulSet, ConfigMap, Secret)
- `variables.tf` / `schema.yaml` — Terraform variables and the Resource Manager wizard schema
- `outputs.tf` — `ask_app_url`, `kubeconfig_command`

## Commercial edition

Customers with a commercial subscription switch a running stack to the commercial image in place, without rebuilding anything:
see `COMMERCIAL.md` and `scripts/switch-edition-oke.sh`.

## Restricting who can connect

Set **Restrict access to these addresses** (`allowed_client_cidrs`, e.g. `203.0.113.7/32,198.51.100.0/24`) to limit who can reach the
load balancers. Blank = open to the internet, which suits a first try-out; it is one more layer on top of the logins once real data is connected.
(On app v0.10.4 and earlier the agent endpoint `/mcp/agent` answered without a login, so the restriction mattered more there; v0.10.5 closes it.)
The stack enforces it in the load balancer subnet's security list; limiting the
node ports or attaching a network security group to the Network Load Balancer does **not** narrow access (both tried, verified live).
Check a deployment with `scripts/verify-secure-deploy.sh <url> <token>`.
