import json
import lzma
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen
from xml.etree import ElementTree


SITE = "https://venomonar.github.io"
ENCODED = "{http://purl.org/rss/1.0/modules/content/}encoded"
MAX_RELEASE_WAIT_SECONDS = 600


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def gh(*args):
    return subprocess.check_output(["gh", "api", *args], text=True).strip()


def due_articles(articles, now):
    due = []
    for article in articles:
        release = datetime.fromisoformat(article["at"])
        if now >= release:
            due.append(article)
    return due


def activate(articles, branch):
    added = []
    for article in articles:
        slug = article["slug"]
        page = f"articles/{slug}/index.html"
        cover = f"assets/{slug}.jpg"
        if Path(page).exists():
            if git("hash-object", page) != article["files"][page]:
                raise RuntimeError(f"The published page differs from the queued article: {slug}")
            continue

        for path, expected in article["prior"].items():
            if git("hash-object", path) != expected:
                raise RuntimeError(f"The site changed before the release of {slug}: {path}")

        if not added:
            git("fetch", "--no-tags", "origin", f"refs/heads/{branch}")
        paths = list(article["files"])
        if article.get("bundle"):
            bundle = subprocess.check_output(["git", "show", f"{article['snapshot']}:{article['bundle']}"])
            edition = json.loads(lzma.decompress(bundle))[slug]
            for name in ("index.html", "rss.xml"):
                Path(name).write_bytes(edition[name].encode("utf-8"))
                paths.remove(name)
            git("add", "--", "index.html", "rss.xml")
        git("restore", f"--source={article['snapshot']}", "--staged", "--worktree", "--", *paths)
        for path in article["files"]:
            if git("hash-object", path) != article["files"][path]:
                raise RuntimeError(f"Incorrect release content: {path}")
        added.append(slug)
    return added


def fetch(path):
    request = Request(f"{SITE}/{path}", headers={"Cache-Control": "no-cache"})
    with urlopen(request, timeout=15) as response:
        return response.read()


def check_publication(slugs):
    try:
        expected = {
            item.findtext("link"): item.findtext(ENCODED, "")
            for item in ElementTree.parse("rss.xml").findall("./channel/item")
        }
        items = ElementTree.fromstring(fetch("rss.xml")).findall("./channel/item")
        for slug in slugs:
            link = f"{SITE}/articles/{slug}/"
            item = next((item for item in items if item.findtext("link") == link), None)
            cover = f"{SITE}/assets/{slug}.jpg"
            if item is None:
                return False
            text = item.findtext(ENCODED, "")
            if cover not in text or text != expected.get(link):
                return False
            page = f"articles/{slug}/index.html"
            if fetch(page) != Path(page).read_bytes() or not fetch(f"assets/{slug}.jpg").startswith(b"\xff\xd8"):
                return False
    except (OSError, URLError, ElementTree.ParseError):
        return False
    return True


def main():
    queue = json.loads(Path(".github/site-releases.json").read_text(encoding="utf-8"))
    queued = queue["articles"]
    if not queued:
        return

    event = os.environ["GITHUB_EVENT_NAME"]
    branch = queue["branch"]
    if event == "push" and os.getenv("RELEASE_APPROVED") != "yes":
        for slug in activate(queued, branch):
            print(f"Validated queued site files: {slug}")
        return

    now = datetime.now(timezone.utc)
    if event == "schedule":
        releases = (datetime.fromisoformat(article["at"]) for article in queued)
        next_release = min((release for release in releases if release > now), default=None)
        if next_release is not None:
            wait_seconds = (next_release - now).total_seconds()
            if wait_seconds <= MAX_RELEASE_WAIT_SECONDS:
                time.sleep(wait_seconds)
                now = datetime.now(timezone.utc)

    articles = due_articles(queued, now)
    if not articles:
        return

    released = activate(articles, branch)
    slugs = released or [articles[-1]["slug"]]
    if released:
        git("config", "user.name", "github-actions[bot]")
        git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
        git("commit", "-m", "Publish scheduled articles: " + ", ".join(released))
        git("push", "origin", "HEAD:main")
    elif check_publication(slugs):
        return

    api = f"repos/{os.environ['GITHUB_REPOSITORY']}/pages/builds"

    build = json.loads(gh("--method", "POST", api))
    build_url = build["url"]
    for attempt in range(12):
        result = json.loads(gh(build_url))
        if result.get("status") == "errored":
            raise RuntimeError("GitHub Pages reported a failed build.")
        if result.get("status") == "built" and check_publication(slugs):
            print("Verified Pages build, article pages, covers and RSS.")
            return
        if attempt < 11:
            time.sleep(15)

    raise RuntimeError("The Pages build or the public RSS could not be verified.")


if __name__ == "__main__":
    main()
