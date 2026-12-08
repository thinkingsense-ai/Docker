"""Governed facts for one vendor in the cyber breach exposure workflow: every row comes from thinking sense's own query path (POST /api/query), so access policy
and the audit log apply and no data is copied. One statement per fact, so each result stays small and each source is named on the approval card."""
import facts as base

query = base.query


def gather(vendor_id):
    n = int(vendor_id)
    vendor = query("SELECT vendor_id, name, tier, country, last_assessed, assessment_rating FROM security.vendors WHERE vendor_id = %d" % n)
    if not vendor: raise RuntimeError("vendor %d not found" % n)
    platforms = query("SELECT platform_id, name, app_id, platform_type, holds_customer_data, config_extract, config_extract_at FROM security.data_platforms WHERE vendor_id = %d ORDER BY platform_id" % n)
    ids = ",".join(str(int(p["platform_id"])) for p in platforms if p.get("config_extract") == "configuration extract imported")
    accounts = query("SELECT account_id, platform_id, account_name, account_type, owner, app_id, auth_method, mfa_required, network_policy, credential_last_rotated, last_login "
                     "FROM security.platform_accounts WHERE platform_id IN (%s) ORDER BY account_id" % ids) if ids else []
    exposures = query("SELECT e.exposure_id, a.account_name, e.source_feed, e.first_seen, e.status FROM security.credential_exposures e JOIN security.platform_accounts a ON a.account_id = e.account_id "
                      "WHERE a.platform_id IN (%s) ORDER BY e.first_seen" % ids) if ids else []
    reach = query("SELECT a.account_name, d.name AS data_asset, d.classification, x.privilege FROM security.platform_accounts a JOIN security.account_asset_access x ON x.account_id = a.account_id "
                  "JOIN security.data_assets d ON d.asset_id = x.asset_id WHERE a.platform_id IN (%s) AND d.holds_personal_data = TRUE ORDER BY a.account_name, d.name" % ids) if ids else []
    checks = query("SELECT check_id, control_id, account_name, request_path, expected_result, actual_result, outcome FROM security.access_checks WHERE platform_id IN (%s) ORDER BY check_id" % ids) if ids else []
    return {"vendor": vendor[0], "platforms": platforms, "accounts": accounts, "exposures": exposures, "reach": reach, "access_checks": checks}
