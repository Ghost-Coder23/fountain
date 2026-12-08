"""Read-only GitHub repository inspection for AcademiaLink extensions.

Only public github.com repository URLs are accepted. The remote manifest is
treated as untrusted data; no repository source files are imported or run.
"""
import base64
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen


REPOSITORY_RE = re.compile(r"^/([A-Za-z0-9_.-]{1,100})/([A-Za-z0-9_.-]{1,100})(?:\.git)?/?$")
MANIFEST_PATH = "academia_module.json"
MAX_MANIFEST_BYTES = 64 * 1024
USER_AGENT = "AcademiaLink-Extension-Inspector/1.0"


class GitHubInspectionError(Exception):
    pass


def parse_public_repository_url(value):
    """Accept only a canonical public GitHub repository URL."""
    if not isinstance(value, str) or len(value) > 300:
        raise GitHubInspectionError("Enter a valid public GitHub repository URL.")
    parsed = urlparse(value.strip())
    match = REPOSITORY_RE.fullmatch(parsed.path or "")
    if parsed.scheme != "https" or parsed.netloc.lower() != "github.com" or not match:
        raise GitHubInspectionError(
            "Use a repository URL in the form https://github.com/owner/repository."
        )
    owner, repository = match.groups()
    if owner in {".", ".."} or repository in {".", ".."}:
        raise GitHubInspectionError("The repository URL is not valid.")
    return owner, repository.removesuffix(".git")


def _github_get(path, max_bytes=256 * 1024):
    request = Request(
        "https://api.github.com" + path,
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urlopen(request, timeout=8) as response:
            payload = response.read(max_bytes + 1)
    except HTTPError as exc:
        if exc.code == 404:
            raise GitHubInspectionError(
                "The repository or academia_module.json manifest was not found. Check that the repository is public and the manifest is at its root."
            ) from exc
        if exc.code == 403:
            raise GitHubInspectionError(
                "GitHub has temporarily rate-limited this inspection. Please try again later."
            ) from exc
        raise GitHubInspectionError("GitHub could not complete the repository inspection.") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise GitHubInspectionError("Could not reach GitHub. Check the URL and try again.") from exc

    if len(payload) > max_bytes:
        raise GitHubInspectionError("The GitHub response is larger than the allowed inspection limit.")
    try:
        return json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GitHubInspectionError("GitHub returned an unreadable response.") from exc


def inspect_public_repository(repository_url):
    """Fetch repository metadata, root manifest and latest Actions run."""
    owner, repository = parse_public_repository_url(repository_url)
    encoded_owner, encoded_repository = quote(owner, safe=""), quote(repository, safe="")
    metadata = _github_get(f"/repos/{encoded_owner}/{encoded_repository}")
    if metadata.get("private") is True or metadata.get("archived") is True:
        raise GitHubInspectionError("The repository must be public and not archived.")

    branch = metadata.get("default_branch")
    if not isinstance(branch, str) or not branch:
        raise GitHubInspectionError("GitHub did not report a default branch.")
    encoded_branch = quote(branch, safe="")
    latest_commit = _github_get(
        f"/repos/{encoded_owner}/{encoded_repository}/commits/{encoded_branch}"
    )
    commit_sha = latest_commit.get("sha")
    if not isinstance(commit_sha, str) or not commit_sha:
        raise GitHubInspectionError("GitHub did not return the default branch commit.")
    manifest_file = _github_get(
        f"/repos/{encoded_owner}/{encoded_repository}/contents/{MANIFEST_PATH}?ref={encoded_branch}",
        max_bytes=MAX_MANIFEST_BYTES * 2,
    )
    if manifest_file.get("type") != "file" or manifest_file.get("encoding") != "base64":
        raise GitHubInspectionError("The root academia_module.json must be a regular JSON file.")
    try:
        raw = base64.b64decode(manifest_file.get("content", ""), validate=True)
        if len(raw) > MAX_MANIFEST_BYTES:
            raise GitHubInspectionError("The extension manifest exceeds the 64 KB limit.")
        manifest = json.loads(raw.decode("utf-8"))
    except GitHubInspectionError:
        raise
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GitHubInspectionError("The root academia_module.json is not valid UTF-8 JSON.") from exc

    ci_status, ci_conclusion = "unknown", ""
    try:
        runs = _github_get(
            f"/repos/{encoded_owner}/{encoded_repository}/actions/runs?branch={encoded_branch}&per_page=1"
        )
        latest = (runs.get("workflow_runs") or [None])[0]
        if latest:
            if latest.get("head_sha") != commit_sha:
                ci_status = "stale"
            else:
                ci_status = str(latest.get("status") or "unknown")[:30]
                ci_conclusion = str(latest.get("conclusion") or "")[:30]
        else:
            ci_status = "not_configured"
    except GitHubInspectionError:
        # Actions access is supplementary; inability to read it must not prevent
        # a metadata-only repository inspection.
        ci_status = "unavailable"

    return {
        "owner": owner,
        "repository": repository,
        "repository_url": f"https://github.com/{owner}/{repository}",
        "branch": branch,
        "commit_sha": commit_sha,
        "manifest": manifest,
        "ci_status": ci_status,
        "ci_conclusion": ci_conclusion,
    }
