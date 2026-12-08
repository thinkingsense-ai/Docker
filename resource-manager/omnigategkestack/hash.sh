#!/bin/sh
# Reads {"password","salt","admin_password","admin_salt"} as JSON on stdin and prints {"hash","admin_hash"}:
# "saltB64:hashB64", PBKDF2-HMAC-SHA256, 210000 iterations, 32-byte key (= PasswordHash in the Server repo).
# python3 does it where it exists (Cloud Shell, a laptop). Google's Infrastructure Manager runner has no python3 but has
# OpenSSL 3, jq and base64, so the same hash is made with `openssl kdf` there (checked: identical output for the same salt).
set -eu
q=$(cat)

if command -v python3 >/dev/null 2>&1; then
  printf '%s' "$q" | python3 -c '
import base64, hashlib, json, sys
q = json.load(sys.stdin)
iterations = 210000  # = PasswordHash.ITERATIONS in the Server repo


def entry(password, salt_b64):
    salt = base64.b64decode(salt_b64)
    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, 32)
    return salt_b64 + ":" + base64.b64encode(key).decode("ascii")


print(json.dumps({"hash": entry(q["password"], q["salt"]), "admin_hash": entry(q["admin_password"], q["admin_salt"])}))
'
  exit 0
fi

command -v openssl >/dev/null 2>&1 && command -v jq >/dev/null 2>&1 || { echo "need python3, or openssl 3 and jq" >&2; exit 1; }

entry() { # password, salt (base64)
  hexsalt=$(printf '%s' "$2" | base64 -d | od -An -tx1 | tr -d ' \n')
  key=$(openssl kdf -keylen 32 -kdfopt digest:SHA256 -kdfopt "pass:$1" -kdfopt "hexsalt:$hexsalt" -kdfopt iter:210000 -binary PBKDF2 | base64 | tr -d '\n')
  printf '%s:%s' "$2" "$key"
}

h=$(entry "$(printf '%s' "$q" | jq -r .password)" "$(printf '%s' "$q" | jq -r .salt)")
a=$(entry "$(printf '%s' "$q" | jq -r .admin_password)" "$(printf '%s' "$q" | jq -r .admin_salt)")
jq -n --arg h "$h" --arg a "$a" '{hash: $h, admin_hash: $a}'
