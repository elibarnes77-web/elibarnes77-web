#!/usr/bin/env python3
"""Rewrite the profile README Projects section from the public GitHub API."""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html import escape
from pathlib import Path

OWNER = os.environ.get("GITHUB_USER", "elibarnes77-web")
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
README_PATH = Path(os.environ.get("README_PATH", "README.md"))
API_ROOT = "https://api.github.com"
USER_AGENT = f"{OWNER}-profile-readme"
START_MARKER = "<!-- PROJECTS:START -->"
END_MARKER = "<!-- PROJECTS:END -->"
EXCLUDED_REPOS = {OWNER.lower(), ".github"}

FEATURED = [
    {
        "name": "mika-live-translator",
        "description": (
            "Live speech translator for Android, fully offline, "
            "speaks in Mika's voice"
        ),
        "links": [
            (
                "Download latest APK",
                "https://github.com/elibarnes77-web/mika-live-translator/releases/latest",
            )
        ],
    },
    {
        "name": "mika-showcase",
        "description": "Mika PC showcase",
        "links": [
            ("Site", "https://elibarnes77-web.github.io/mika-showcase/"),
        ],
    },
]
FEATURED_BY_NAME = {item["name"]: item for item in FEATURED}


def api_request(url: str) -> tuple[object, dict[str, str]]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"

    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
            return payload, {k.lower(): v for k, v in response.headers.items()}
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None, {}
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub API {error.code} for {url}: {detail}") from error


def next_link(headers: dict[str, str]) -> str | None:
    link = headers.get("link", "")
    for part in link.split(","):
        section = part.strip()
        if 'rel="next"' not in section:
            continue
        match = re.search(r"<([^>]+)>", section)
        if match:
            return match.group(1)
    return None


def paginate(url: str) -> list[dict]:
    items: list[dict] = []
    next_url: str | None = url
    while next_url:
        payload, headers = api_request(next_url)
        if payload is None:
            break
        if not isinstance(payload, list):
            raise RuntimeError(f"Expected a list from {next_url}")
        items.extend(payload)
        next_url = next_link(headers)
    return items


def list_public_repos() -> list[dict]:
    query = urllib.parse.urlencode(
        {"per_page": 100, "type": "owner", "sort": "pushed", "direction": "desc"}
    )
    repos = paginate(f"{API_ROOT}/users/{OWNER}/repos?{query}")
    public_repos = []
    for repo in repos:
        name = str(repo.get("name", ""))
        if repo.get("private"):
            continue
        if name.lower() in EXCLUDED_REPOS:
            continue
        public_repos.append(repo)
    return public_repos


def latest_release(repo_name: str) -> dict | None:
    payload, _headers = api_request(
        f"{API_ROOT}/repos/{OWNER}/{repo_name}/releases/latest"
    )
    if isinstance(payload, dict) and payload.get("html_url"):
        return payload
    return None


def format_date(value: str | None) -> str:
    if not value:
        return "Unknown"
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return stamp.astimezone(timezone.utc).strftime("%b %d, %Y")


def download_url(release: dict) -> str:
    assets = release.get("assets") or []
    for asset in assets:
        name = str(asset.get("name", "")).lower()
        url = asset.get("browser_download_url")
        if url and name.endswith((".apk", ".exe", ".msi", ".zip", ".dmg")):
            return str(url)
    if assets and assets[0].get("browser_download_url"):
        return str(assets[0]["browser_download_url"])
    return str(release["html_url"])


def repo_description(repo: dict) -> str:
    featured = FEATURED_BY_NAME.get(repo["name"])
    if featured:
        return featured["description"]
    description = (repo.get("description") or "").strip()
    return description or "No description provided."


def extra_links(repo: dict) -> list[tuple[str, str]]:
    links: list[tuple[str, str]] = []
    featured = FEATURED_BY_NAME.get(repo["name"])
    if featured:
        links.extend(featured["links"])

    homepage = (repo.get("homepage") or "").strip()
    if homepage and all(homepage != url for _label, url in links):
        links.append(("Website", homepage))
    return links


def render_repo(repo: dict, featured: bool) -> str:
    name = escape(repo["name"], quote=False)
    html_url = escape(repo["html_url"], quote=True)
    description = escape(repo_description(repo), quote=False)
    language = escape(repo.get("language") or "—", quote=False)
    stars = int(repo.get("stargazers_count") or 0)
    updated = escape(format_date(repo.get("pushed_at") or repo.get("updated_at")))
    star_label = "star" if stars == 1 else "stars"

    lines = [
        "<tr>",
        '<td valign="top">',
        f'<p><a href="{html_url}"><strong>{name}</strong></a>'
        + (" · <em>Featured</em>" if featured else "")
        + (" · <em>Archived</em>" if repo.get("archived") else "")
        + "</p>",
        f"<p>{description}</p>",
        (
            "<p><sub>"
            f"Language: {language} · ★ {stars} {star_label} · Updated {updated}"
            "</sub></p>"
        ),
    ]

    release = latest_release(repo["name"])
    detail_bits: list[str] = []
    if release:
        tag = escape(str(release.get("tag_name") or release.get("name") or "latest"), quote=False)
        release_url = escape(str(release["html_url"]), quote=True)
        asset_url = escape(download_url(release), quote=True)
        detail_bits.append(
            f'Latest release: <a href="{release_url}">{tag}</a>'
            f' · <a href="{asset_url}">Download</a>'
        )

    for label, url in extra_links(repo):
        detail_bits.append(
            f'<a href="{escape(url, quote=True)}">{escape(label, quote=False)}</a>'
        )

    if detail_bits:
        lines.append("<p>" + " · ".join(detail_bits) + "</p>")

    lines.extend(["</td>", "</tr>"])
    return "\n".join(lines)


def sort_repos(repos: list[dict]) -> list[dict]:
    featured_names = [item["name"] for item in FEATURED]
    by_name = {repo["name"]: repo for repo in repos}
    ordered: list[dict] = []

    for name in featured_names:
        repo = by_name.pop(name, None)
        if repo:
            ordered.append(repo)

    remaining = sorted(
        by_name.values(),
        key=lambda repo: repo.get("pushed_at") or repo.get("updated_at") or "",
        reverse=True,
    )
    ordered.extend(remaining)
    return ordered


def render_projects(repos: list[dict]) -> str:
    featured_names = {item["name"] for item in FEATURED}
    if not repos:
        body = "<p>No public repositories to show yet.</p>"
    else:
        rows = [
            render_repo(repo, featured=repo["name"] in featured_names) for repo in repos
        ]
        body = "\n".join(
            [
                '<table width="100%">',
                *rows,
                "</table>",
            ]
        )

    return "\n".join(
        [
            START_MARKER,
            "<p><sub>This list updates automatically from public GitHub repositories.</sub></p>",
            body,
            END_MARKER,
        ]
    )


def replace_projects_section(readme: str, section: str) -> str:
    pattern = re.compile(
        re.escape(START_MARKER) + r".*?" + re.escape(END_MARKER),
        re.DOTALL,
    )
    if not pattern.search(readme):
        raise RuntimeError(
            f"README is missing {START_MARKER} / {END_MARKER} markers"
        )
    return pattern.sub(section, readme, count=1)


def main() -> int:
    repos = sort_repos(list_public_repos())
    section = render_projects(repos)
    original = README_PATH.read_text(encoding="utf-8")
    updated = replace_projects_section(original, section)
    if updated == original:
        print("Projects section already up to date.")
        return 0
    README_PATH.write_text(updated, encoding="utf-8")
    names = ", ".join(repo["name"] for repo in repos) or "(none)"
    print(f"Updated projects section: {names}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:  # noqa: BLE001 - workflow should fail loudly
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1)
