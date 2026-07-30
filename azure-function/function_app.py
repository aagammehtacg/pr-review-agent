"""
function_app.py — Azure Function HTTP trigger for ADO PR Service Hook events.

This replaces webhook_server.py. Instead of running the review inline,
it calls the Azure Pipelines REST API to queue a pipeline run, which is
the recommended pattern for Azure Functions (keep functions short-lived).

Environment variables required (set in Function App → Configuration):
  ADO_PAT                   Personal Access Token (Code Read + PR Read/Write + Build Read/Write)
  ADO_PIPELINE_ORG_URL      https://dev.azure.com/aagammehta
  ADO_PIPELINE_PROJECT      TeamRadiants (the project where THIS pipeline lives)
  ADO_PIPELINE_ID           Numeric ID of azure-pipelines-pr-review.yml pipeline
  WEBHOOK_SECRET            (optional) shared secret set in ADO service hook
"""

import json
import hmac
import hashlib
import logging
import base64
import os

import azure.functions as func
import requests

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)

# ── Config from environment ───────────────────────────────────────────────────
ADO_PAT              = os.environ.get("ADO_PAT", "")
PIPELINE_ORG_URL     = os.environ.get("ADO_PIPELINE_ORG_URL", "").rstrip("/")
PIPELINE_PROJECT     = os.environ.get("ADO_PIPELINE_PROJECT", "")
PIPELINE_ID          = os.environ.get("ADO_PIPELINE_ID", "")   # numeric pipeline ID
WEBHOOK_SECRET       = os.environ.get("WEBHOOK_SECRET", "")


def _ado_headers() -> dict:
    token = base64.b64encode(f":{ADO_PAT}".encode()).decode()
    return {
        "Authorization": f"Basic {token}",
        "Content-Type":  "application/json",
    }


def _verify_signature(signature_header: str, body: bytes) -> bool:
    """Validate optional HMAC-SHA1 signature from ADO service hook."""
    if not WEBHOOK_SECRET:
        return True   # no secret configured — skip check
    if not signature_header.startswith("sha1="):
        return False
    expected = "sha1=" + hmac.new(
        WEBHOOK_SECRET.encode(), body, hashlib.sha1
    ).hexdigest()
    return hmac.compare_digest(signature_header, expected)


def _extract_pr_context(payload: dict) -> dict | None:
    """
    Pull PR fields from the ADO service hook payload.
    Works for: git.pullrequest.created | git.pullrequest.updated
    """
    try:
        resource = payload["resource"]
        return {
            "pr_id":   str(resource["pullRequestId"]),
            "repo":    resource["repository"]["name"],
            "project": resource["repository"]["project"]["name"],
            "org_url": payload["resourceContainers"]["collection"]["baseUrl"].rstrip("/"),
        }
    except (KeyError, TypeError):
        return None


def _queue_pipeline_run(pr_context: dict) -> dict:
    """
    Calls the Azure Pipelines REST API to queue a run of the review pipeline,
    passing PR details as runtime parameters.
    """
    url = (
        f"{PIPELINE_ORG_URL}/{PIPELINE_PROJECT}"
        f"/_apis/pipelines/{PIPELINE_ID}/runs?api-version=7.1"
    )
    body = {
        "resources": {
            "repositories": {
                "self": {"refName": "refs/heads/main"}
            }
        },
        "templateParameters": {
            "ado_org_url":    pr_context["org_url"],
            "ado_project":    pr_context["project"],
            "ado_repo_name":  pr_context["repo"],
            "pr_id":          pr_context["pr_id"],
        },
    }
    resp = requests.post(url, headers=_ado_headers(), json=body, timeout=15)
    resp.raise_for_status()
    return resp.json()


# ── Azure Function endpoint ───────────────────────────────────────────────────

@app.route(route="pr-review", methods=["GET", "POST"])
def pr_review_trigger(req: func.HttpRequest) -> func.HttpResponse:
    """
    HTTP trigger — registers as the ADO Service Hook target URL.
    GET  → health check
    POST → process service hook payload
    """

    # ── Health check ─────────────────────────────────────────────────────────
    if req.method == "GET":
        return func.HttpResponse(
            json.dumps({"status": "ok", "service": "AI PR Review Agent"}),
            mimetype="application/json",
            status_code=200,
        )

    # ── Read body once ────────────────────────────────────────────────────────
    raw_body = req.get_body()

    # ── Optional signature verification ──────────────────────────────────────
    sig_header = req.headers.get("X-Hub-Signature", "")
    if not _verify_signature(sig_header, raw_body):
        logging.warning("Signature mismatch — rejecting request.")
        return func.HttpResponse("Unauthorized", status_code=401)

    # ── Parse payload ─────────────────────────────────────────────────────────
    try:
        payload = json.loads(raw_body)
    except Exception:
        return func.HttpResponse("Invalid JSON body.", status_code=400)

    # ── Filter to PR events only ──────────────────────────────────────────────
    event_type = payload.get("eventType", "")
    if event_type not in ("git.pullrequest.created", "git.pullrequest.updated"):
        logging.info("Ignoring event type: %s", event_type)
        return func.HttpResponse(
            json.dumps({"message": f"Event '{event_type}' ignored."}),
            mimetype="application/json",
            status_code=200,
        )

    # ── Extract PR context ────────────────────────────────────────────────────
    pr_context = _extract_pr_context(payload)
    if not pr_context:
        logging.error("Could not extract PR context from payload.")
        return func.HttpResponse("Bad payload structure.", status_code=400)

    logging.info(
        "PR event: %s — PR #%s in %s/%s",
        event_type, pr_context["pr_id"], pr_context["project"], pr_context["repo"]
    )

    # ── Queue the review pipeline run ─────────────────────────────────────────
    try:
        run = _queue_pipeline_run(pr_context)
        run_id  = run.get("id", "unknown")
        run_url = run.get("_links", {}).get("web", {}).get("href", "")
        logging.info("Pipeline run queued: ID=%s  URL=%s", run_id, run_url)

        return func.HttpResponse(
            json.dumps({
                "message":    "Review pipeline queued.",
                "pr_id":      pr_context["pr_id"],
                "repo":       pr_context["repo"],
                "pipeline_run_id": run_id,
                "pipeline_url":    run_url,
            }),
            mimetype="application/json",
            status_code=202,
        )
    except requests.HTTPError as exc:
        logging.error("Failed to queue pipeline: %s", exc)
        return func.HttpResponse(
            json.dumps({"error": "Failed to queue pipeline run.", "detail": str(exc)}),
            mimetype="application/json",
            status_code=500,
        )
