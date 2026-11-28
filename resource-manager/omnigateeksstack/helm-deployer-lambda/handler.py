import json
import os
import subprocess
import time
import urllib.request
import base64
import hashlib
import boto3
import botocore.exceptions
import botocore.session
from botocore.signers import RequestSigner

TASK_ROOT = os.environ.get("LAMBDA_TASK_ROOT", "/var/task")
CHART_PATH = os.path.join(TASK_ROOT, "omnigate-chart")
STORAGECLASS_PATH = os.path.join(TASK_ROOT, "storageclass.yaml")
KUBECONFIG_PATH = "/tmp/kubeconfig"


KNOWN_PACKS = ("supply-chain", "manufacturing", "it-risk", "smithsonian", "bom", "treasury")


def pack_selection(raw):
    """The form's `DemoPacks` (a CloudFormation CommaDelimitedList: a list of strings, [""] when empty; a plain comma-separated string is accepted too) as the chart's `demoDatasets`
    value, or None when nothing was chosen (then the single `demoDataset` rules). The form's Rules and the chart check the same things; this is the deployer's own check, so a
    mistake fails here with a clear message instead of deep inside Helm."""
    items = raw if isinstance(raw, (list, tuple)) else str(raw or "").split(",")
    packs = []
    for item in items:
        p = str(item).strip()
        if p and p not in packs: packs.append(p)
    unknown = [p for p in packs if p not in KNOWN_PACKS]
    if unknown:
        raise ValueError("DemoPacks: %s is not a pack (choose from %s)" % (", ".join(repr(u) for u in unknown), ", ".join(KNOWN_PACKS)))
    if "smithsonian" in packs and len(set(packs) | ({"supply-chain"} if "manufacturing" in packs else set())) != len(KNOWN_PACKS):
        raise ValueError("DemoPacks: the Smithsonian pack is only deployed together with all six packs for now")
    return "{" + ",".join(packs) + "}" if packs else None


SIX_PACKS = ("supply-chain", "manufacturing", "it-risk", "smithsonian", "bom", "treasury")


def agency_values(props, packs, dataset):
    """The form's `InstallAgency`, `AgencyWorkflows`, `AgencyFeed` and `AgencyTour` as chart values. Agency needs the chart-only `agency-risk` pack (the IT-risk investigation data), which is added to whatever
    the form chose: the DemoPacks list if it has one, else the single Demo data (all-packs means all six). Returns {} when Agency is not installed. `packs` is pack_selection()'s
    "{a,b}" string or None."""
    install = str(props.get("InstallAgency", "false")).strip().lower() == "true"
    workflows = str(props.get("AgencyWorkflows", "false")).strip().lower() == "true"
    feed = str(props.get("AgencyFeed", "false")).strip().lower() == "true"
    tour = str(props.get("AgencyTour", "false")).strip().lower() == "true"
    if workflows and not install:
        raise ValueError("AgencyWorkflows needs InstallAgency=true")
    if feed and not install:
        raise ValueError("AgencyFeed needs InstallAgency=true")
    if tour and not install:
        raise ValueError("AgencyTour needs InstallAgency=true")
    if not install:
        return {}
    base = packs[1:-1].split(",") if packs else (list(SIX_PACKS) if dataset == "all-packs" else [dataset or "supply-chain"])
    sel = base + [p for p in ("agency-risk",) if p not in base]
    out = {"agency.enabled": "true", "demoDatasets": "{" + ",".join(sel) + "}"}
    if workflows:
        out["agency.workflows.enabled"] = "true"
    if feed:
        out["agency.feed.enabled"] = "true"
    if tour:
        out["agency.tour.readOnly"] = "true"
    image = str(props.get("AgencyImage") or "").strip()
    if image:
        out["agency.image"] = image
    wf_image = str(props.get("AgencyWorkflowsImage") or "").strip()
    if wf_image:
        out["agency.workflows.image"] = wf_image
    return out


def agency_url(props, host):
    """The Agency address for the stack output: https on its own port (the chart's default TLS, 8097), or "" when Agency is not installed or its load balancer has no name yet."""
    if str(props.get("InstallAgency", "false")).strip().lower() != "true" or not host:
        return ""
    return f"https://{host}:8097/"


def send_response(event, context, status, reason="", data=None, physical_resource_id=None):
    response_body = json.dumps({
        "Status": status,
        "Reason": reason or f"See CloudWatch Logs: {context.log_stream_name}",
        "PhysicalResourceId": physical_resource_id or event.get("PhysicalResourceId") or context.log_stream_name,
        "StackId": event["StackId"],
        "RequestId": event["RequestId"],
        "LogicalResourceId": event["LogicalResourceId"],
        "NoEcho": False,
        "Data": data or {},
    }).encode("utf-8")
    req = urllib.request.Request(
        event["ResponseURL"], data=response_body, method="PUT",
        headers={"Content-Type": "", "Content-Length": str(len(response_body))},
    )
    urllib.request.urlopen(req)


def get_bearer_token(cluster_name, region):
    # Same STS-presigned-URL technique `aws eks get-token` / kubectl's aws-iam-authenticator
    # exec plugin uses -- no extra CLI binary needed, just boto3 (already in the Lambda runtime).
    session = botocore.session.get_session()
    client = session.create_client("sts", region_name=region)
    service_id = client.meta.service_model.service_id
    signer = RequestSigner(
        service_id, region, "sts", "v4",
        session.get_credentials(), session.get_component("event_emitter"),
    )
    params = {
        "method": "GET",
        "url": f"https://sts.{region}.amazonaws.com/?Action=GetCallerIdentity&Version=2011-06-15",
        "body": {},
        "headers": {"x-k8s-aws-id": cluster_name},
        "context": {},
    }
    signed_url = signer.generate_presigned_url(params, region_name=region, expires_in=900, operation_name="")
    token = "k8s-aws-v1." + base64.urlsafe_b64encode(signed_url.encode("utf-8")).decode("utf-8").rstrip("=")
    return token


def write_kubeconfig(cluster_name, region, path):
    eks = boto3.client("eks", region_name=region)
    cluster = eks.describe_cluster(name=cluster_name)["cluster"]
    endpoint = cluster["endpoint"]
    ca = cluster["certificateAuthority"]["data"]
    token = get_bearer_token(cluster_name, region)
    kubeconfig = f"""apiVersion: v1
kind: Config
clusters:
- cluster:
    server: {endpoint}
    certificate-authority-data: {ca}
  name: cluster
contexts:
- context:
    cluster: cluster
    user: aws
  name: ctx
current-context: ctx
users:
- name: aws
  user:
    token: {token}
"""
    with open(path, "w") as f:
        f.write(kubeconfig)


SECRET_WORDS = ("password", "token", "apikey", "license", "licence", "keystore", "secret", "appusers", "authusers")


def redact_args(args):
    """The command line for an error message, with the value of every `key=value` whose key names a secret replaced: the message goes into the CloudFormation stack events and the
    CloudWatch log, where anyone who can read the stack can see it (a failed Helm step once put the Anthropic key and the admin token there)."""
    out = []
    for a in args:
        k, sep, _ = str(a).partition("=")
        out.append(k + "=<redacted>" if sep and any(w in k.lower() for w in SECRET_WORDS) else str(a))
    return out


def run_cmd(binary, args, timeout=540):
    env = dict(os.environ)
    env["KUBECONFIG"] = KUBECONFIG_PATH
    # Lambda's $HOME is read-only -- `helm repo add` (and Helm's config/cache dirs generally)
    # need a writable HOME. Confirmed live: "Error: mkdir .config: read-only file system".
    env["HOME"] = "/tmp"
    env["XDG_CONFIG_HOME"] = "/tmp/.config"
    env["XDG_CACHE_HOME"] = "/tmp/.cache"
    env["XDG_DATA_HOME"] = "/tmp/.local/share"
    result = subprocess.run([binary] + args, capture_output=True, text=True, env=env, timeout=timeout)
    print(f"{binary} stdout:", result.stdout)
    print(f"{binary} stderr:", result.stderr)
    if result.returncode != 0:
        safe_args = " ".join(redact_args(args))
        raise RuntimeError(f"{binary} command failed: {safe_args}\n{result.stderr}")
    return result.stdout


def run_helm(args):
    return run_cmd("helm", args)


# PBKDF2-HMAC-SHA256, 210000 iterations, 32-byte key, 16-byte salt, "saltB64:hashB64" -- the format
# of the app's own com.omnigate.http.auth.PasswordHash (pinned by PasswordHashTest in the Server
# repo; change ITERATIONS here in the same release if it ever changes there).
ITERATIONS = 210000


def _salt_of(entry, username):
    parts = (entry or "").split(":")
    if len(parts) >= 3 and parts[0] == username:
        try:
            base64.b64decode(parts[1], validate=True)
            return parts[1]
        except ValueError:
            return None
    return None


def previous_users(release_name, namespace):
    # The users strings of the release already installed, or {} on a first install. Hashes only
    # (never a password), and nothing here is logged.
    # Deliberately NOT run_cmd/run_helm: those print stdout to the function's logs, and `helm get
    # values` also carries the LLM API key and admin token that were passed with --set.
    env = dict(os.environ, KUBECONFIG=KUBECONFIG_PATH, HOME="/tmp", XDG_CONFIG_HOME="/tmp/.config",
               XDG_CACHE_HOME="/tmp/.cache", XDG_DATA_HOME="/tmp/.local/share")
    try:
        result = subprocess.run(["helm", "get", "values", release_name, "--namespace", namespace, "-o", "json"],
                                capture_output=True, text=True, env=env, timeout=60)
        if result.returncode != 0:
            return {}
        return (json.loads(result.stdout or "{}") or {}).get("omnigate") or {}
    except Exception:
        return {}


def hash_password(password, salt_b64=None):
    salt = base64.b64decode(salt_b64) if salt_b64 else os.urandom(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS, 32)
    return base64.b64encode(salt).decode("ascii") + ":" + base64.b64encode(key).decode("ascii")


def compute_password_hashes(app_username, app_password, admin_username, admin_password, release_name, namespace):
    # Issue #59: a fresh random salt on every update changed the Secret's hashes, so
    # `checksum/secret` changed and the pod restarted even when only an unrelated setting changed.
    # The salt is reused from the installed release when it is the same user, so an unchanged
    # password gives an identical hash and no restart; a first install or a new user gets a new salt.
    prior = previous_users(release_name, namespace)
    return (
        hash_password(app_password, _salt_of(prior.get("appUsers"), app_username)),
        hash_password(admin_password, _salt_of(prior.get("authUsers"), admin_username)),
    )


def ensure_lbc(cluster_name, region, vpc_id, role_arn):
    # Without this, Kubernetes Services of type LoadBalancer fall back to AWS's deprecated
    # in-tree provisioner, which only creates Classic ELBs. Same lesson as OCI's own security
    # list fix: a Classic LB buffers Server-Sent Events, breaking the Ask app's live streaming
    # trace. Installed idempotently on every deploy since it's cheap and this Lambda has no
    # persistent state to know if a previous deploy already did it.
    # Already installed (an update of an existing stack): leave it alone. Re-running the chart regenerates its webhook certificate, and for
    # a while afterwards every Service change fails with "failed calling webhook mservice.elbv2.k8s.aws" (seen on the first in-place stack update).
    try:
        run_cmd("helm", ["status", "aws-load-balancer-controller", "--namespace", "kube-system"], timeout=60)
        print("aws-load-balancer-controller already installed; leaving it as is")
        return
    except Exception:
        pass
    run_cmd("helm", ["repo", "add", "eks-charts", "https://aws.github.io/eks-charts"], timeout=60)
    run_cmd("helm", ["repo", "update"], timeout=60)
    run_cmd("helm", [
        "upgrade", "--install", "aws-load-balancer-controller", "eks-charts/aws-load-balancer-controller",
        "--namespace", "kube-system",
        "--set", f"clusterName={cluster_name}",
        "--set", f"region={region}",
        "--set", f"vpcId={vpc_id}",
        "--set", "serviceAccount.create=true",
        "--set", "serviceAccount.name=aws-load-balancer-controller",
        "--set", f"serviceAccount.annotations.eks\\.amazonaws\\.com/role-arn={role_arn}",
        "--wait", "--timeout", "5m",
    ])


def get_lb_hostname(namespace, service_name, timeout=180):
    deadline = time.time() + timeout
    while time.time() < deadline:
        hostname = run_cmd(
            "kubectl",
            ["get", "svc", service_name, "-n", namespace,
             "-o", "jsonpath={.status.loadBalancer.ingress[0].hostname}"],
            timeout=30,
        ).strip()
        if hostname:
            return hostname
        time.sleep(10)
    return ""


def ensure_storageclass():
    # EKS has no built-in CSI driver (unlike OKE) -- the EBS CSI Addon provisions the driver
    # itself but not a StorageClass to use it, so Postgres's PVC would sit Pending forever
    # without this.
    run_cmd("kubectl", ["apply", "-f", STORAGECLASS_PATH], timeout=60)


def _find_cluster_load_balancers(elbv2, cluster_name):
    # The Load Balancer Controller tags every LB it creates with elbv2.k8s.aws/cluster=<name>
    # (confirmed live against an actual created NLB) -- NOT the kubernetes.io/cluster/<name>=owned
    # convention that EC2 subnets/security groups outside the LBC's own resources use.
    lbs = elbv2.describe_load_balancers().get("LoadBalancers", [])
    if not lbs:
        return []
    arns = [lb["LoadBalancerArn"] for lb in lbs]
    owned = []
    for td in elbv2.describe_tags(ResourceArns=arns)["TagDescriptions"]:
        tags = {t["Key"]: t["Value"] for t in td["Tags"]}
        if tags.get("elbv2.k8s.aws/cluster") == cluster_name:
            owned.append(td["ResourceArn"])
    return owned


def wait_for_lb_cleanup(cluster_name, region, timeout=240):
    # `helm uninstall --wait` waits for the Service object's finalizer to clear, which is
    # supposed to mean the Load Balancer Controller already deleted the underlying NLB -- but
    # confirmed live: even with the controller alive and healthy the whole time, an NLB can be
    # left fully orphaned (never even started deleting) after a normal `helm uninstall`. Rather
    # than trust the finalizer, poll for the LB to actually disappear, and if it's still there
    # after a reasonable wait, delete it (and its security groups) directly -- otherwise it
    # permanently blocks this same stack's later VPC/IGW deletion.
    elbv2 = boto3.client("elbv2", region_name=region)
    deadline = time.time() + timeout
    owned = []
    while time.time() < deadline:
        owned = _find_cluster_load_balancers(elbv2, cluster_name)
        if not owned:
            return
        time.sleep(10)

    print(f"WARNING: {len(owned)} load balancer(s) for cluster {cluster_name} still present "
          f"after {timeout}s -- deleting directly so VPC teardown isn't blocked: {owned}")
    sg_ids = set()
    for arn in owned:
        try:
            lb = elbv2.describe_load_balancers(LoadBalancerArns=[arn])["LoadBalancers"][0]
            sg_ids.update(lb.get("SecurityGroups", []))
        except Exception as e:
            print(f"describe_load_balancers failed for {arn}: {e}")
        try:
            elbv2.delete_load_balancer(LoadBalancerArn=arn)
        except Exception as e:
            print(f"delete_load_balancer failed for {arn}: {e}")

    if sg_ids:
        # ENIs take a little while to detach after delete_load_balancer returns; security group
        # deletion fails with DependencyViolation until they do.
        ec2 = boto3.client("ec2", region_name=region)
        sg_deadline = time.time() + 60
        remaining = set(sg_ids)
        while remaining and time.time() < sg_deadline:
            for sg_id in list(remaining):
                try:
                    ec2.delete_security_group(GroupId=sg_id)
                    remaining.discard(sg_id)
                except Exception:
                    pass
            if remaining:
                time.sleep(10)
        for sg_id in remaining:
            print(f"WARNING: could not delete security group {sg_id} (still has dependencies)")


def lambda_handler(event, context):
    # Confirmed live: this redacted ResourceProperties but NOT OldResourceProperties (present on
    # Update events), which meant the *previous* AppPassword value was logged to CloudWatch in
    # plaintext on every password change. Both must be scrubbed the same way.
    REDACT = {"AppPassword", "AdminPassword", "AdminApiToken", "ImagePullAuthToken", "License", "LlmApiKey", "HelmSetSensitiveValues"}
    safe_event = {
        k: v for k, v in event.items() if k not in ("ResourceProperties", "OldResourceProperties")
    }
    for key in ("ResourceProperties", "OldResourceProperties"):
        if key in event:
            safe_event[key] = {k: v for k, v in event[key].items() if k not in REDACT}
    print("event:", json.dumps(safe_event))

    props = event.get("ResourceProperties", {})
    request_type = event["RequestType"]
    cluster_name = props["ClusterName"]
    region = props.get("Region", os.environ.get("AWS_REGION"))
    release_name = props.get("ReleaseName", "omnigate")
    namespace = props.get("Namespace", "default")
    physical_id = f"{cluster_name}/{namespace}/{release_name}"

    try:
        write_kubeconfig(cluster_name, region, KUBECONFIG_PATH)

        if request_type in ("Create", "Update"):
            packs = pack_selection(props.get("DemoPacks"))          # first, so a mistake fails in seconds, not after the cluster add-ons
            ensure_storageclass()
            ensure_lbc(cluster_name, region, props["VpcId"], props["LbcRoleArn"])
            app_username = props.get("AppUsername", "demo")
            app_password = props["AppPassword"]
            admin_username = props.get("AdminUsername") or "admin"
            # Blank admin password = same as the Ask-app password.
            admin_password = props.get("AdminPassword") or app_password
            password_hash, admin_hash = compute_password_hashes(app_username, app_password, admin_username, admin_password, release_name, namespace)

            set_values = dict(props.get("HelmSetValues", {}))
            set_values.setdefault("storageClassName", "gp3")
            if packs: set_values["demoDatasets"] = packs             # wins over demoDataset in the chart; the Rules on the form stop both being used
            set_values.update(agency_values(props, packs, set_values.get("demoDataset")))     # Agency adds its own pack to the choice
            # Local admin login for the admin console, admin API and /mcp: without it those are open
            # to anyone who can reach the load balancer.
            set_sensitive_values = {
                "omnigate.appUsers": f"{app_username}:{password_hash}::",
                "omnigate.authUsers": f"{admin_username}:{admin_hash}:admin",
            }
            if props.get("AdminApiToken"):
                set_sensitive_values["omnigate.adminApiToken"] = props["AdminApiToken"]
            # Optional source-address allow-list for the load balancer; blank = open. Passed as a
            # Helm list literal ({a,b}); the Network Load Balancer controller turns it into
            # security-group rules.
            cidrs = [c for c in props.get("AllowedClientCidrs", "").replace(" ", "").split(",") if c]
            set_values["service.loadBalancerSourceRanges"] = "{" + ",".join(cidrs) + "}"
            if props.get("LlmApiKey"):
                set_sensitive_values["omnigate.llmApiKey"] = props["LlmApiKey"]
            args = [
                "upgrade", "--install", release_name, CHART_PATH,
                "--namespace", namespace, "--create-namespace",
                "--wait", "--timeout", "8m",
            ]
            for k, v in set_values.items():
                args += ["--set", f"{k}={v}"]
            for k, v in set_sensitive_values.items():
                args += ["--set", f"{k}={v}"]
            # Commercial edition: the registry credential goes in through --set-file so an Auth Token containing commas,
            # braces or other characters Helm's --set parser treats specially arrives byte for byte.
            license_path = None
            if props.get("License"):
                # --set-file so the token reaches the chart byte for byte. Blank passes nothing and the chart keeps the licence
                # already in the cluster.
                license_path = "/tmp/omnigate-license"
                with open(license_path, "w") as f:
                    f.write(props["License"])
                os.chmod(license_path, 0o600)
                args += ["--set-file", f"omnigate.license={license_path}"]
            pull_token_path = None
            if props.get("ImagePullUsername") and props.get("ImagePullAuthToken"):
                pull_token_path = "/tmp/omnigate-pull-token"
                with open(pull_token_path, "w") as f:
                    f.write(props["ImagePullAuthToken"])
                os.chmod(pull_token_path, 0o600)
                args += ["--set", f"image.pullUsername={props['ImagePullUsername']}",
                         "--set-file", f"image.pullAuthToken={pull_token_path}"]
            # Approves the trusted demo questions after install (the chart's post-install hook logs in as the admin).
            # --set-file so a password with commas or braces arrives byte for byte.
            # HTTPS is on by default (a self-signed certificate is made at first start unless a PKCS12 is supplied). A supplied
            # keystore and its password go in through --set-file so they arrive byte for byte.
            https_on = str(props.get("EnableHttps", "true")).lower() == "true"
            args += ["--set", f"tls.enabled={'true' if https_on else 'false'}",
                     "--set", f"tls.httpsOnly={'true' if str(props.get('HttpsOnly', 'true')).lower() == 'true' else 'false'}"]
            tls_paths = []
            tls_values = {}
            if https_on and props.get("TlsKeystoreSecretArn"):
                # The certificate is in Secrets Manager (a CloudFormation parameter holds at most 4096 characters): JSON with
                # "keystore" (base64 PKCS12) and "password".
                secret = None
                for attempt in range(4):
                    try:
                        raw = boto3.client("secretsmanager", region_name=region).get_secret_value(SecretId=props["TlsKeystoreSecretArn"])["SecretString"]
                        secret = json.loads(raw)
                        break
                    except botocore.exceptions.ClientError as e:
                        code = e.response.get("Error", {}).get("Code", "ClientError")
                        # A permission added in this same update can take a few seconds to take effect; retry that, nothing else.
                        if code == "AccessDeniedException" and attempt < 3:
                            print(f"secret not readable yet ({code}); retrying in 15s")
                            time.sleep(15)
                            continue
                        raise RuntimeError(f"could not read the certificate secret named in TlsKeystoreSecretArn: {code}. Check the ARN, the region, "
                                           "and that the secret uses the default AWS-managed key (aws/secretsmanager).")
                    except ValueError:
                        raise RuntimeError("the secret named in TlsKeystoreSecretArn is not JSON; it must be "
                                           '{"keystore": "<base64 PKCS12>", "password": "<password>"}')
                try:
                    tls_values = {"keystore": secret["keystore"], "keystorePassword": secret["password"]}
                except (KeyError, TypeError) as e:
                    raise RuntimeError('the secret named in TlsKeystoreSecretArn must be JSON with "keystore" (base64 PKCS12) and "password"; missing %s' % e)
            elif https_on and props.get("TlsKeystoreBase64"):
                tls_values = {"keystore": props["TlsKeystoreBase64"], "keystorePassword": props.get("TlsKeystorePassword", "")}
            for name, value in tls_values.items():
                path = f"/tmp/omnigate-tls-{name}"
                with open(path, "w") as f:
                    f.write(value)
                os.chmod(path, 0o600)
                tls_paths.append(path)
                args += ["--set-file", f"tls.{name}={path}"]
            admin_pw_path = "/tmp/omnigate-admin-password"
            with open(admin_pw_path, "w") as f:
                f.write(admin_password)
            os.chmod(admin_pw_path, 0o600)
            args += ["--set", "seedDemoQuestions.enabled=true",
                     "--set", f"seedDemoQuestions.adminUser={admin_username}",
                     "--set-file", f"seedDemoQuestions.adminPassword={admin_pw_path}"]
            try:
                # The controller's webhook can be briefly unreachable while its pods settle; that fails any Service change. Retry that, and only that.
                for attempt in range(5):
                    try:
                        run_helm(args)
                        break
                    except RuntimeError as e:
                        if "failed calling webhook" not in str(e) or attempt == 4:
                            raise
                        print(f"load balancer controller webhook not ready (attempt {attempt + 1}); retrying in 30s")
                        time.sleep(30)
            finally:
                for leftover in (pull_token_path, license_path, admin_pw_path, *tls_paths):
                    if leftover and os.path.exists(leftover):
                        os.remove(leftover)
            lb_host = get_lb_hostname(namespace, f"{release_name}-omnigate-http")
            ask_app_url = (f"https://{lb_host}/" if https_on else f"http://{lb_host}:8080/") if lb_host else ""
            agency_host = get_lb_hostname(namespace, f"{release_name}-agency") if str(props.get("InstallAgency", "false")).strip().lower() == "true" else ""
            send_response(event, context, "SUCCESS", physical_resource_id=physical_id,
                          data={"AskAppUrl": ask_app_url, "AgencyUrl": agency_url(props, agency_host)})

        elif request_type == "Delete":
            try:
                run_helm(["uninstall", release_name, "--namespace", namespace, "--wait", "--timeout", "5m"])
            except Exception as e:
                print("uninstall error (continuing so stack deletion isn't blocked):", e)
            try:
                # `helm uninstall` deletes the StatefulSet but deliberately leaves its
                # volumeClaimTemplates-created PVCs behind -- standard Kubernetes data-safety
                # behavior. Left alone, that's permanent: once this same Delete tears down the
                # node group/cluster next, the EBS CSI driver is gone too, so nothing ever
                # processes the PVC's deletion and its backing EBS volume is orphaned for good.
                # Confirmed on the OCI sibling stack (omnigateokestack) -- seven abandoned
                # 50GB block volumes from past test deploys, never reclaimed the same way. Delete
                # the PVCs now, while the cluster/CSI driver are still alive, so the volume
                # actually gets reclaimed instead of orphaned.
                run_cmd("kubectl", ["delete", "pvc", "--all", "--namespace", namespace,
                                     "--wait=true", "--timeout=120s"])
            except Exception as e:
                print("pvc cleanup error (continuing so stack deletion isn't blocked):", e)
            try:
                # The PVC object disappears first; the EBS volume is deleted by the CSI controller just AFTER. Returning now
                # lets CloudFormation tear down the node group, which kills the controller mid-delete and orphans the volume
                # (thinkingsense-ai/Docker#83). Wait for the PersistentVolumes themselves to go.
                run_cmd("kubectl", ["wait", "--for=delete", "pv", "--all", "--timeout=100s"], timeout=130)
            except Exception as e:
                print("volume cleanup did not finish (continuing so stack deletion isn't blocked):", e)
            try:
                wait_for_lb_cleanup(cluster_name, region)
            except Exception as e:
                print("lb cleanup check error (continuing so stack deletion isn't blocked):", e)
            send_response(event, context, "SUCCESS", physical_resource_id=event.get("PhysicalResourceId", physical_id))

    except Exception as e:
        print("ERROR:", repr(e))
        send_response(event, context, "FAILED", reason=str(e)[:1000], physical_resource_id=physical_id)
