#!/usr/bin/env python3
"""Refresh the values in dark_mode.svg and light_mode.svg.

Only values and their dot leaders change. Each "label .... value" cell keeps
its character count, so the columns of the monospace card never move.
"""
import calendar
import json
import os
import re
import sys
import urllib.request
from datetime import date, datetime, timezone
from html import escape, unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
USER = os.environ.get("CARD_USER", "janoschbl")
SKIP_LANGUAGES = {"HTML", "CSS", "SCSS"}


def graphql(query, **variables):
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {os.environ['GITHUB_TOKEN']}"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        body = json.load(response)
    if body.get("errors"):
        sys.exit(f"GitHub API error: {body['errors']}")
    return body["data"]


def account_age(created, today):
    months = (today.year - created.year) * 12 + today.month - created.month
    if today.day < min(created.day, calendar.monthrange(today.year, today.month)[1]):
        months -= 1
    year, month = divmod(created.month - 1 + months, 12)
    year, month = created.year + year, month + 1
    anchor = date(year, month, min(created.day, calendar.monthrange(year, month)[1]))
    parts = zip((months // 12, months % 12, (today - anchor).days), ("year", "month", "day"))
    return ", ".join(f"{n} {unit}{'' if n == 1 else 's'}" for n, unit in parts)


def fetch():
    """Public data only, so a local run and the Action give the same numbers."""
    data = graphql(
        """query($user: String!, $prs: String!, $issues: String!) {
          user(login: $user) {
            createdAt
            followers { totalCount }
            repositoriesContributedTo(privacy: PUBLIC, contributionTypes: [COMMIT, PULL_REQUEST, ISSUE]) { totalCount }
            repositories(first: 100, privacy: PUBLIC, ownerAffiliations: OWNER) {
              totalCount
              nodes {
                name isFork stargazerCount forkCount pushedAt
                languages(first: 20) { edges { size node { name } } }
              }
            }
          }
          prs: search(type: ISSUE, query: $prs) { issueCount }
          issues: search(type: ISSUE, query: $issues) { issueCount }
        }""",
        user=USER,
        prs=f"author:{USER} is:pr is:public",
        issues=f"author:{USER} is:issue is:public",
    )
    user = data["user"]
    created = datetime.fromisoformat(user["createdAt"].replace("Z", "+00:00")).date()
    today = datetime.now(timezone.utc).date()

    commits = 0
    for year in range(created.year, today.year + 1):
        span = graphql(
            """query($user: String!, $from: DateTime!, $to: DateTime!) {
              user(login: $user) { contributionsCollection(from: $from, to: $to) { totalCommitContributions } }
            }""",
            user=USER,
            **{"from": f"{year}-01-01T00:00:00Z", "to": f"{year}-12-31T23:59:59Z"},
        )
        commits += span["user"]["contributionsCollection"]["totalCommitContributions"]

    repos = user["repositories"]["nodes"]
    sizes = {}
    for repo in repos:
        if repo["isFork"]:
            continue
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            if name not in SKIP_LANGUAGES:
                sizes[name] = sizes.get(name, 0) + edge["size"]
    total = sum(sizes.values()) or 1
    languages = [f"{name} {round(size * 100 / total)}%"
                 for name, size in sorted(sizes.items(), key=lambda item: -item[1])[:3]]
    top = max(repos, key=lambda r: (r["stargazerCount"], r["forkCount"], r["pushedAt"] or ""))

    return {
        "Uptime": account_age(created, today),
        "Languages": languages,
        "Repos": user["repositories"]["totalCount"],
        "Stars": sum(r["stargazerCount"] for r in repos),
        "Forks": sum(r["forkCount"] for r in repos),
        "Followers": user["followers"]["totalCount"],
        "Commits": commits,
        "Contributed": user["repositoriesContributedTo"]["totalCount"],
        "PRs": data["prs"]["issueCount"],
        "Issues": data["issues"]["issueCount"],
        "Top repo": top["name"],
    }


def fit(value, room):
    """Shorten a value until it fits: drop list entries, then cut with an ellipsis."""
    if isinstance(value, list):
        while len(value) > 1 and len(", ".join(value)) > room:
            value = value[:-1]
        value = ", ".join(value)
    value = str(value)
    return value if len(value) <= room else value[: room - 1] + "…"


def render(svg, values):
    for label, value in values.items():
        cell = re.compile(
            rf'(>\. {re.escape(label)}: </tspan><tspan fill="[^"]*">)(\.+)'
            r'(</tspan><tspan fill="[^"]*"> )([^<]*)(</tspan>)'
        )

        def replace(match):
            width = len(match[2]) + len(unescape(match[4]))
            text = fit(value, width - 2)  # always leave at least two dots
            return match[1] + "." * (width - len(text)) + match[3] + escape(text, quote=False) + match[5]

        svg, count = cell.subn(replace, svg)
        if count != 1:
            sys.exit(f"Expected one '{label}' row, found {count}")
    return svg


def main():
    values = fetch()
    # Render both files before writing, so a failure leaves both untouched.
    cards = {path: render(path.read_text(encoding="utf-8"), values)
             for path in (ROOT / "dark_mode.svg", ROOT / "light_mode.svg")}
    for path, svg in cards.items():
        path.write_text(svg, encoding="utf-8")
    print(json.dumps(values, indent=2))


if __name__ == "__main__":
    main()
