import base64
import os
import requests
import json # Ensure json is imported for potential use in error handling or other methods

class AdoClient:
    """Handles all communication with the Azure DevOps REST API."""

    API_VERSION = "7.1" # Keep this as it is a valid API version for many endpoints

    def __init__(self, org_url: str, project: str, repo: str,
                 pr_id: str, access_token: str) -> None:
        self.org_url = org_url
        self.project = project
        self.repo = repo
        self.pr_id = pr_id
        self.access_token = access_token

        # REST API base URLs (NOT the web UI /_git/ path)
        self._api_base = f"{org_url}/{project}/_apis/git/repositories/{repo}"
        self._pr       = f"{self._api_base}/pullRequests/{pr_id}"

        # Setup headers for authentication
        self._headers = {
            "Authorization": f"Basic {base64.b64encode(f':{self.access_token}'.encode()).decode()}",
            "Content-Type": "application/json"
        }

    def _get(self, url: str) -> dict:
        resp = requests.get(url, headers=self._headers, timeout=30)
        resp.raise_for_status()
        if 'application/json' in resp.headers.get('Content-Type', '') and resp.text:
            return resp.json()
        return {} # Return empty dict if no content or not JSON, but status was OK

    def _patch(self, url: str, body: dict) -> dict:
        resp = requests.patch(url, headers=self._headers, json=body, timeout=30)
        resp.raise_for_status()
        if 'application/json' in resp.headers.get('Content-Type', '') and resp.text:
            return resp.json()
        return {} # Return empty dict if no content or not JSON, but status was OK

    def _post(self, url: str, body: dict) -> dict:
        resp = requests.post(url, headers=self._headers, json=body, timeout=30)
        resp.raise_for_status()
        if 'application/json' in resp.headers.get('Content-Type', '') and resp.text:
            return resp.json()
        elif resp.status_code == 204: # No Content
            return {} # Return an empty dictionary for no content
        else:
            print(f"Warning: Expected JSON or 204 No Content for POST but received Content-Type: {resp.headers.get('Content-Type', 'N/A')} and status: {resp.status_code}")
            print(f"Raw response text: {resp.text}")
            # If it's not JSON and not 204, it's an unexpected response
            # Attempt to return text, or raise error if needed based on expected behavior
            raise requests.exceptions.JSONDecodeError(
                f"Expected JSON for POST but got {resp.headers.get('Content-Type', 'N/A')}",
                resp.text, 0
            )


    def get_pr_details(self) -> dict:
        """
        Retrieves the details of the current pull request.
        """
        pr_url = f"{self._pr}?api-version={self.API_VERSION}"
        return self._get(pr_url)

    def get_changed_files(self) -> list:
        """
        Retrieves detailed file change objects for a Pull Request across all iterations.
        This includes properties like 'path', 'changeType', 'url', and 'originalPath'.
        """
        all_changed_files = {} # Use a dictionary to store unique files by path

        # 1. Get all iterations for the PR
        iterations_url = f"{self._pr}/iterations?api-version={self.API_VERSION}"
        iterations_response = self._get(iterations_url)
        iterations = iterations_response.get("value", [])

        # Process iterations from newest to oldest to ensure latest changes are recorded
        # This handles cases where a file might be modified, then renamed, then modified again.
        # However, for simply getting the *final state* of changed files, iterating all
        # and letting the later iteration overwrite earlier ones for the same path is sufficient.
        # For simplicity, we just gather all changes and unique them by path later.

        if not iterations:
            return [] # No iterations, no changed files

        # Get changes for each iteration
        for iteration in iterations:
            iteration_id = iteration["id"]
            changes_url = f"{self._pr}/iterations/{iteration_id}/changes?api-version={self.API_VERSION}"
            changes_response = self._get(changes_url)
            
            # The 'changes' key contains the list of file change objects
            for change in changes_response.get("changeEntries", []):
                # Azure DevOps file change objects usually have a 'item' property
                # and sometimes a 'changeType'.
                # We want to store the full change object if it has a path
                if 'item' in change and 'path' in change['item']:
                    # Use the 'path' as a unique key. If a file is changed in multiple
                    # iterations, the last iteration's change object will be kept,
                    # which is usually what you want for the *final* state of changes.
                    all_changed_files[change['item']['path']] = change
                elif 'path' in change: # Fallback if 'item' isn't directly present (less common)
                     all_changed_files[change['path']] = change

        # Convert the dictionary values back to a list of file change objects
        return list(all_changed_files.values())

    def post_review_thread(self, comment_content: str) -> dict:
        """
        Posts a general review comment as a new thread on the PR overview.
        """
        threads_url = f"{self._pr}/threads?api-version={self.API_VERSION}"
        thread_payload = {
            "comments": [
                {
                    "content": comment_content,
                    "commentType": 1
                }
            ],
            "status": 1
        }
        return self._post(threads_url, thread_payload)

    def post_file_thread(self, comment_content: str, file_path: str) -> dict:
        """
        Posts a review comment anchored to a specific file in the PR.
        The comment appears on the Files tab under that file.
        file_path should start with '/' e.g. '/src/Controllers/UsersController.cs'
        """
        threads_url = f"{self._pr}/threads?api-version={self.API_VERSION}"
        thread_payload = {
            "comments": [
                {
                    "content": comment_content,
                    "commentType": 1
                }
            ],
            "status": 1,
            "threadContext": {
                "filePath": file_path   # anchors comment to this file
            }
        }
        return self._post(threads_url, thread_payload)

    def update_review_comment(self, thread_id: int, comment_id: int, new_content: str) -> dict:
        """
        Updates an existing comment within a thread on the pull request.
        """
        update_url = f"{self._pr}/threads/{thread_id}/comments/{comment_id}?api-version={self.API_VERSION}"
        patch_payload = {"content": new_content}
        return self._patch(update_url, patch_payload)

    def update_review_thread_status(self, thread_id: int, comment_id: int, new_status: int) -> dict:
        """
        Updates the status of a specific comment in a thread.
        New status options: 1 (Active), 2 (Resolved), 3 (Closed), 4 (By Design), 5 (Wont Fix)
        """
        update_url = f"{self._pr}/threads/{thread_id}/comments/{comment_id}?api-version={self.API_VERSION}"
        patch_payload = {"status": new_status}
        return self._patch(update_url, patch_payload)

    def get_file_content(self, file_path: str, commit_id: str) -> str:
        """
        Retrieves the content of a specific file at a given commit ID.
        Uses the REST API items endpoint (not the web UI path).
        """
        file_url = (
            f"{self._api_base}/items"
            f"?path={file_path}"
            f"&versionDescriptor.versionType=commit"
            f"&versionDescriptor.version={commit_id}"
            f"&api-version={self.API_VERSION}"
        )
        resp = requests.get(file_url, headers=self._headers, timeout=30)
        resp.raise_for_status()
        return resp.text  # Azure DevOps returns raw file content for text files