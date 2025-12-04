#!/usr/bin/env python3
# src/fetch_articles.py
"""
Robust article fetcher that writes newline-delimited JSON (NDJSON) per day.

Features:
- Fetches articles from configured sources (uses your existing fetch_site_articles)
- Produces data/raw/YYYY-MM-DD.ndjson (append-safe, idempotent)
- Adds fields: id, source_domain, published_at, fetched_at, title, url, text
- Avoids duplicates by id (hash of url|published_at)
- Keeps polite delays to avoid hammering sites
"""

from pathlib import Path
from datetime import datetime
from urllib.parse import urlparse
import hashlib
import json
import time

# keep your existing helpers
try:
    from utils import load_config, clean_text, save_json  # your repo helpers
except Exception:
    # fallback placeholders if utils not present — you probably have utils, so ignore this
    def load_config():
        return {"sources": [], "scrape_max_articles_per_site": 40, "min_article_length": 200}

    def clean_text(t):
        return t

    def save_json(obj, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")

# newspaper imports used by your existing fetch function
from newspaper import Article, build

def article_id(url: str, published_at: str) -> str:
    key = f"{url}|{published_at or ''}"
    return hashlib.sha1(key.encode()).hexdigest()

def source_domain_from_url(url: str) -> str:
    try:
        net = urlparse(url).netloc
        if net.startswith("www."):
            net = net[4:]
        return net
    except Exception:
        return "unknown"

def append_ndjson(article: dict, out_path: Path):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # append a single JSON object (ndjson)
    with out_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(article, ensure_ascii=False) + "\n")

def fetch_site_articles(site_url, max_articles=40, min_length=200):
    """
    Uses newspaper.build to iterate site articles, parse, and return list of article dicts.
    Keeps behavior similar to your original function but returns raw dicts (title, url, publish_date, text).
    """
    paper = build(site_url, memoize_articles=False)
    results = []
    count = 0
    for article in paper.articles:
        if count >= max_articles:
            break
        try:
            a = Article(article.url)
            a.download()
            a.parse()
            text = clean_text(a.text or "")
            if not text or len(text) < min_length:
                continue
            results.append({
                "source": site_url,
                "url": article.url,
                "title": a.title or "",
                "publish_date": str(a.publish_date) if a.publish_date else None,
                "text": text
            })
            count += 1
            time.sleep(0.5)  # polite pause
        except Exception:
            # ignore per-article errors to be resilient
            continue
    return results

def main():
    cfg = load_config()
    sources = cfg.get("sources", [])
    max_per_site = cfg.get("scrape_max_articles_per_site", 40)
    min_length = cfg.get("min_article_length", 200)

    # today's filename (UTC)
    today = datetime.utcnow().strftime("%Y-%m-%d")
    out_path = Path(f"data/raw/{today}.ndjson")

    # read existing ids for idempotency
    seen_ids = set()
    if out_path.exists():
        try:
            with out_path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    try:
                        obj = json.loads(line)
                        if "id" in obj:
                            seen_ids.add(obj["id"])
                    except Exception:
                        continue
        except Exception:
            seen_ids = set()

    total_new = 0
    for s in sources:
        print(f"Fetching from {s} ...")
        articles = fetch_site_articles(s, max_per_site, min_length)
        print(f"  got {len(articles)} articles from {s}")
        for a in articles:
            url = a.get("url", "")
            published_raw = a.get("publish_date") or a.get("published_at") or ""
            # normalize publish date string if needed (leave as-is if can't parse)
            published_iso = str(published_raw) if published_raw else ""
            art = {
                "id": article_id(url, published_iso),
                "source_domain": source_domain_from_url(url),
                "url": url,
                "title": a.get("title", ""),
                "published_at": published_iso,
                "fetched_at": datetime.utcnow().isoformat() + "Z",
                "text": a.get("text", "")
            }
            if art["id"] in seen_ids:
                continue
            append_ndjson(art, out_path)
            seen_ids.add(art["id"])
            total_new += 1

    print(f"Appended {total_new} new articles to {out_path}")

if __name__ == "__main__":
    main()