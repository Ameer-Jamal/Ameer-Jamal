"""Select and render dynamic featured GitHub project cards (standard library only)."""

import html
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

OWNER = "Ameer-Jamal"
EXCLUDED_NAMES = {
    "ameer-jamal",
    "ameer-jamal.github.io",
    "ameer-readme-activity-graph",
    "codex-android",
}
API_URL = f"https://api.github.com/users/{OWNER}/repos"
PER_PAGE = 100
MAX_PAGES = 20
PROJECTS_PER_GROUP = 3
CARD_WIDTH = 270
WIDGET_DIR = "./Assets/widgets"
REPOSITORY_NAME = re.compile(r"[A-Za-z0-9_.-]{1,100}")


def _parse_time(value):
    """Return a UTC timestamp for an ISO-8601 string, or 0.0 if unusable."""
    if not isinstance(value, str):
        return 0.0
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _stars(repo):
    value = repo.get("stargazers_count", 0)
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return max(value, 0)


def _eligible(repo):
    if not isinstance(repo, dict):
        return False
    name = repo.get("name")
    if not isinstance(name, str) or not REPOSITORY_NAME.fullmatch(name) or name in {".", ".."}:
        return False
    if name.casefold() in EXCLUDED_NAMES:
        return False
    if repo.get("private") is True:
        return False
    return not (repo.get("fork") or repo.get("archived") or repo.get("disabled"))


def select_projects(repositories):
    """Return up to six repos: three most recently pushed, then three most starred.

    The starred group never repeats a recently updated repo. Fewer repos are
    returned when the eligible pool is small.
    """
    if not isinstance(repositories, (list, tuple)):
        return []
    pool = {repo["name"].casefold(): repo for repo in repositories if _eligible(repo)}

    def name_key(repo):
        return (repo["name"].lower(), repo["name"])

    recent = sorted(
        pool.values(), key=lambda r: (-_parse_time(r.get("pushed_at")),) + name_key(r)
    )[:PROJECTS_PER_GROUP]
    taken = {repo["name"].casefold() for repo in recent}
    remaining = [repo for name, repo in pool.items() if name not in taken]
    starred = sorted(
        remaining,
        key=lambda r: (-_stars(r), -_parse_time(r.get("pushed_at"))) + name_key(r),
    )[:PROJECTS_PER_GROUP]
    return recent + starred


def list_repositories():
    """Fetch public repositories of OWNER via the GitHub REST API.

    Raises RuntimeError on any request, decoding, or validation failure.
    """
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "profile-featured-projects",
    }
    token = os.environ.get("GH_TOKEN")
    repositories = []
    for page in range(1, MAX_PAGES + 1):
        query = urllib.parse.urlencode(
            {"type": "owner", "sort": "pushed", "per_page": PER_PAGE, "page": page}
        )
        request = urllib.request.Request(f"{API_URL}?{query}", headers=headers)
        if token:
            request.add_unredirected_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                payload = json.load(response)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise RuntimeError(f"GitHub repository listing failed: {exc}") from exc
        if not isinstance(payload, list):
            raise RuntimeError("GitHub repository listing was not a JSON list")
        for item in payload:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                raise RuntimeError("GitHub repository listing contained a bad entry")
            repositories.append(item)
        if len(payload) < PER_PAGE:
            return repositories
    raise RuntimeError("GitHub repository listing exceeded the page limit")


def _card(repo, index):
    name = repo["name"]
    return (
        f'  <a href="https://github.com/{OWNER}/{urllib.parse.quote(name, safe="")}"><img\n'
        f'      width="{CARD_WIDTH}"\n'
        f'      src="{WIDGET_DIR}/featured-{index}.svg"\n'
        f'      alt="{html.escape(name, quote=True)}"\n'
        f"    /></a>"
    )


def _row(title, cards):
    return (
        f'<h3 align="center">{html.escape(title)}</h3>\n\n'
        f'<p align="center">\n' + "\n".join(cards) + "\n</p>"
    )


def featured_markup(projects):
    """Return HTML with a 'Recently updated' row and a 'Most starred' row."""
    cards = [_card(repo, i) for i, repo in enumerate(projects, start=1)]
    rows = []
    recent, starred = cards[:PROJECTS_PER_GROUP], cards[PROJECTS_PER_GROUP:]
    if recent:
        rows.append(_row("Recently updated", recent))
    if starred:
        rows.append(_row("Most starred", starred))
    return "\n\n".join(rows)
