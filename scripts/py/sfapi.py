"""Thin sf CLI wrappers. Auth is delegated to the CLI; no tokens are handled here."""
import json
import os
import subprocess
import tempfile

API = "v68.0"
ORG = os.environ.get("THRASHER_ORG", "thrasher")
VERBOSE = os.environ.get("THRASHER_VERBOSE", "1") == "1"


class SfError(RuntimeError):
    pass


def _run(args, timeout=300):
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def _log(method, path, body=None, resp=None):
    if not VERBOSE:
        return
    print(f"\n\033[36m→ {method} {path}\033[0m")
    if body is not None:
        print(json.dumps(body, indent=2)[:2500])
    if resp is not None:
        print("\033[32m← " + json.dumps(resp, indent=2)[:2500] + "\033[0m")


def rest(path, method="GET", body=None, quiet=False):
    if not path.startswith("/services/"):
        path = f"/services/data/{API}{path}"
    args = ["sf", "api", "request", "rest", path, "--target-org", ORG, "--method", method]
    if body is not None:
        args += ["--body", json.dumps(body)]
    rc, out, err = _run(args)
    text = out.strip()
    try:
        resp = json.loads(text) if text else {}
    except json.JSONDecodeError:
        raise SfError(f"{method} {path} -> {text[:400]}")
    if rc != 0 and not text:
        raise SfError(f"{method} {path} failed: {err.strip()[-400:]}")
    if not quiet:
        _log(method, path, body, resp)
    if isinstance(resp, list) and resp and isinstance(resp[0], dict) and "errorCode" in resp[0]:
        raise SfError(f"{method} {path}: {resp[0].get('errorCode')}: {resp[0].get('message')}")
    return resp


def query(soql):
    rc, out, err = _run(["sf", "data", "query", "-q", soql, "--target-org", ORG, "--json"])
    try:
        d = json.loads(out)
    except json.JSONDecodeError:
        raise SfError(f"query failed: {(out or err)[:300]}")
    if d.get("status") != 0:
        raise SfError(f"query failed: {d.get('message', '')[:300]}")
    return d["result"]["records"]


def one(soql):
    rows = query(soql)
    if not rows:
        raise SfError(f"no rows: {soql}")
    return rows[0]


def create(sobject, fields, quiet=False):
    resp = rest(f"/sobjects/{sobject}", "POST", fields, quiet=quiet)
    if not resp.get("success"):
        raise SfError(f"create {sobject}: {resp}")
    return resp["id"]


def delete(sobject, rec_id):
    # `sf api request rest --method DELETE` refuses a request with no body.
    rc, out, err = _run(["sf", "data", "delete", "record", "-s", sobject, "-i", rec_id,
                         "--target-org", ORG, "--json"])
    if rc != 0:
        raise SfError(f"delete {sobject} {rec_id}: {(out or err).strip()[-400:]}")


def update(sobject, rec_id, fields, quiet=False):
    return rest(f"/sobjects/{sobject}/{rec_id}", "PATCH", fields, quiet=quiet)


def apex(code):
    with tempfile.NamedTemporaryFile("w", suffix=".apex", delete=False) as fh:
        fh.write(code)
        path = fh.name
    try:
        rc, out, err = _run(["sf", "apex", "run", "--file", path, "--target-org", ORG])
        blob = out + err
        if "Executed successfully" not in blob:
            raise SfError("apex failed: " + blob[blob.find("Error"):][:500])
        return [l.rsplit("|DEBUG|", 1)[-1].strip() for l in blob.splitlines()
                if "USER_DEBUG" in l and "|DEBUG|" in l]
    finally:
        os.unlink(path)
