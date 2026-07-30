"""
pr_review_agent.py — Entry point and orchestrator.
This file only coordinates the other modules — no API calls, no AI, no formatting.
"""

import os
import sys

from config import load_config
from ado_client import AdoClient
from azure_openai_client import AzureOpenAIReviewer
from comment_builder import build_file_comment, build_summary_comment


def run() -> None:
    # ── 1. Load configuration ─────────────────────────────────────────────────
    cfg = load_config()
    print(f"=== AI PR Review Agent ===")
    print(f"PR #{cfg.pr_id} | Repo: {cfg.ado_repo} | Project: {cfg.ado_project}")

    # ── 2. Connect to Azure DevOps ────────────────────────────────────────────
    ado = AdoClient(
        org_url=cfg.ado_org_url,
        project=cfg.ado_project,
        repo=cfg.ado_repo,
        pr_id=cfg.pr_id,
        access_token=cfg.access_token,
    )

    # ── 3. Fetch PR metadata and changed files ────────────────────────────────
    pr_details    = ado.get_pr_details()
    changed_files = ado.get_changed_files()
    print(f"PR: {pr_details.get('title')}")
    print(f"Changed files to review: {len(changed_files)}")

    if not changed_files:
        ado.post_review_thread("AI PR Review\nNo reviewable code files found. Skipping.")
        return

    # ── 4. Review each file with Azure OpenAI ───────────────────────────────
    reviewer = AzureOpenAIReviewer(
        api_key=cfg.azure_openai_api_key,
        endpoint=cfg.azure_openai_endpoint,
        deployment=cfg.azure_openai_deployment,
        api_version=cfg.azure_openai_api_version,
        max_file_chars=cfg.max_file_chars,
    )
    commit_id = pr_details["lastMergeSourceCommit"]["commitId"]
    file_reviews: list[tuple[str, str]] = []

    for i, file_change_object in enumerate(changed_files, 1):
        item = file_change_object.get('item', {})
        path = item.get('path')
        change_type = file_change_object.get('changeType', '')

        # Skip entries with no path
        if not path:
            print(f"[{i}/{len(changed_files)}] Skipping: no path")
            continue
        # Skip folder entries
        if item.get('isFolder', False) or path.endswith('/'):
            print(f"[{i}/{len(changed_files)}] Skipping folder: {path}")
            continue
        # Skip deleted files (no longer fetchable at commitId)
        if 'delete' in str(change_type).lower():
            print(f"[{i}/{len(changed_files)}] Skipping deleted file: {path}")
            continue
        # Skip non-code file types (config, assets, docs)
        ext = os.path.splitext(path)[1].lower()
        if ext in cfg.skip_extensions:
            print(f"[{i}/{len(changed_files)}] Skipping non-code file: {path}")
            continue

        print(f"[{i}/{len(changed_files)}] Reviewing: {path}")
        try:
            content = ado.get_file_content(path, commit_id)
        except Exception as exc:
            print(f"  Warning: could not fetch {path}: {exc}")
            continue
        if content.strip():
            review = reviewer.review_file(path, content)
            file_reviews.append((path, review))
            # Post individual comment anchored to this file immediately
            ado.post_file_thread(build_file_comment(path, review), path)
            print(f"  Comment posted on: {path}")

    # ── 5. Post summary comment on the PR overview ────────────────────────────
    if file_reviews:
        summary = build_summary_comment(pr_details, file_reviews)
        ado.post_review_thread(summary)
        print(f"Summary posted — {len(file_reviews)} file(s) reviewed.")
    else:
        print("All files were empty or unreadable. Nothing posted.")


if __name__ == "__main__":
    try:
        run()
    except EnvironmentError as exc:
        # Missing env vars — show a clean message, not a raw traceback
        print(f"\n Configuration error:\n{exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        # Any other failure — print and exit with failure code so pipeline marks step red
        print(f"\n Unexpected error: {exc!r}", file=sys.stderr)
        sys.exit(1)
