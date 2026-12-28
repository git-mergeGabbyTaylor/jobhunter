#!/usr/bin/env python3
"""Lightweight, zero-LLM-token job board fetcher and keyword pre-filter.

Queries public JSON endpoints for Greenhouse, Lever, and Ashby boards defined in
config/boards.json, filters out previously seen jobs (data/seen_jobs.json),
scores keyword/title overlap against data/profile.json, and saves promising
candidates to data/jobs/<slug>/job.md + metadata.json for agent review.

Usage:
    python3 scripts/search_jobs.py [--limit 15] [--min-prefilter 2] [--include-seen]
"""

import argparse
import html
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROFILE_PATH = ROOT / "data" / "profile.json"
BOARDS_PATH = ROOT / "config" / "boards.json"
SEEN_PATH = ROOT / "data" / "seen_jobs.json"
STAGING_PATH = ROOT / "data" / "staging_candidates.json"
JOBS_DIR = ROOT / "data" / "jobs"

USER_AGENT = "AntigravityJobHunt/1.0 (+https://github.com)"


def fetch_json(url: str, timeout: int = 12) -> dict | list | None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError):
        return None


def strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"<(br|p|div|li|h[1-6]|tr)[^>]*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:72] or "job"


def safe_filename(text: str) -> str:
    """Sanitize a string for use in human-readable filenames."""
    cleaned = re.sub(r'[<>:"/\\|?*]+', "-", text).strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:80] or "Untitled"


def fetch_greenhouse(company: str) -> list[dict]:
    url = f"https://boards-api.greenhouse.io/v1/boards/{company}/jobs?content=true"
    data = fetch_json(url)
    if not isinstance(data, dict):
        return []
    results = []
    for job in data.get("jobs", []):
        loc = (job.get("location") or {}).get("name", "")
        results.append(
            {
                "id": f"gh:{company}:{job.get('id')}",
                "source": "greenhouse",
                "company": company,
                "title": job.get("title", ""),
                "location": loc,
                "url": job.get("absolute_url", ""),
                "description": strip_html(job.get("content", "")),
            }
        )
    return results


def fetch_lever(company: str) -> list[dict]:
    url = f"https://api.lever.co/v0/postings/{company}?mode=json"
    data = fetch_json(url)
    if not isinstance(data, list):
        return []
    results = []
    for job in data:
        cats = job.get("categories") or {}
        loc = cats.get("location", "")
        desc_parts = [job.get("descriptionPlain") or strip_html(job.get("description", ""))]
        for lst in job.get("lists", []):
            desc_parts.append(f"\n## {lst.get('text', '')}\n{strip_html(lst.get('content', ''))}")
        if job.get("additionalPlain"):
            desc_parts.append(job["additionalPlain"])
        results.append(
            {
                "id": f"lever:{company}:{job.get('id')}",
                "source": "lever",
                "company": company,
                "title": job.get("text", ""),
                "location": loc,
                "url": job.get("hostedUrl", ""),
                "description": "\n".join(p for p in desc_parts if p).strip(),
            }
        )
    return results


def fetch_ashby(company: str) -> list[dict]:
    url = f"https://api.ashbyhq.com/posting-api/job-board/{company}"
    data = fetch_json(url)
    if not isinstance(data, dict):
        return []
    results = []
    for job in data.get("jobs", []):
        loc = job.get("location", "")
        if job.get("isRemote") and "remote" not in loc.lower():
            loc = f"{loc} (Remote)".strip()
        desc = job.get("descriptionPlain") or strip_html(job.get("descriptionHtml", ""))
        results.append(
            {
                "id": f"ashby:{company}:{job.get('id')}",
                "source": "ashby",
                "company": company,
                "title": job.get("title", ""),
                "location": loc,
                "url": job.get("jobUrl", ""),
                "description": desc,
            }
        )
    return results


def location_matches(job_loc: str, profile_search: dict) -> bool:
    if not job_loc:
        return True
    jl = job_loc.lower()
    # Skip clearly non-US regions when user's preferred locations are US-based
    non_us_markers = (
        "emea", "apac", "latam", "europe", "uk", "united kingdom", "london",
        "dublin", "ireland", "germany", "berlin", "munich", "france", "paris",
        "sweden", "stockholm", "netherlands", "amsterdam", "spain", "madrid",
        "canada", "toronto", "vancouver", "india", "bengaluru", "bangalore",
        "singapore", "australia", "sydney", "melbourne", "japan", "tokyo", "brazil",
    )
    us_markers = ("us", "u.s.", "united states", "california", "ca", "remote - us", "americas")
    pref_locs = " ".join(profile_search.get("locations", [])).lower()
    user_is_us = any(m in pref_locs for m in ("ca", "ny", "tx", "us", "united states", "los angeles", "culver city"))
    if user_is_us and any(m in jl for m in non_us_markers) and not any(u in jl for u in us_markers):
        return False

    if profile_search.get("remote_only"):
        if "remote" in jl:
            return True
        for loc in profile_search.get("locations", []):
            city = loc.split(",")[0].strip().lower()
            if city and city != "remote" and city in jl:
                return True
        return False
    return True


def score_job(job: dict, profile_search: dict) -> tuple[int, list[str]]:
    title_l = job["title"].lower()
    desc_l = job["description"].lower()
    hits: list[str] = []
    score = 0

    for target in profile_search.get("target_titles", []):
        t_words = [w for w in target.lower().split() if len(w) > 2]
        if target.lower() in title_l:
            score += 5
            hits.append(f"title:{target}")
        elif t_words and all(w in title_l for w in t_words):
            score += 4
            hits.append(f"title~:{target}")

    for kw in profile_search.get("keywords", []):
        kw_l = kw.lower()
        if kw_l in title_l:
            score += 3
            hits.append(f"title_kw:{kw}")
        elif kw_l in desc_l:
            score += 1
            hits.append(kw)

    return score, hits


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch and pre-filter job listings.")
    parser.add_argument("--limit", type=int, default=15, help="Max candidate jobs to output")
    parser.add_argument("--min-prefilter", type=int, default=3, help="Minimum prefilter score")
    parser.add_argument("--include-seen", action="store_true", help="Include previously seen jobs")
    parser.add_argument(
        "--boards",
        nargs="+",
        help="Override boards to query (e.g. --boards ashby lever)",
    )
    args = parser.parse_args()

    if not PROFILE_PATH.is_file():
        print(f"Error: {PROFILE_PATH} not found. Copy data/profile.example.json first.", file=sys.stderr)
        return 1
    if not BOARDS_PATH.is_file():
        print(f"Error: {BOARDS_PATH} not found.", file=sys.stderr)
        return 1

    profile = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    search_cfg = profile.get("search", {})
    boards = json.loads(BOARDS_PATH.read_text(encoding="utf-8"))

    seen: dict = {}
    if SEEN_PATH.is_file():
        seen = json.loads(SEEN_PATH.read_text(encoding="utf-8"))

    all_jobs: list[dict] = []
    board_list = args.boards if args.boards else search_cfg.get("boards", ["greenhouse", "lever", "ashby"])
    enabled_boards = set(b.lower() for b in board_list)

    if "greenhouse" in enabled_boards:
        for company in boards.get("greenhouse", []):
            all_jobs.extend(fetch_greenhouse(company))
    if "lever" in enabled_boards:
        for company in boards.get("lever", []):
            all_jobs.extend(fetch_lever(company))
    if "ashby" in enabled_boards:
        for company in boards.get("ashby", []):
            all_jobs.extend(fetch_ashby(company))

    candidates: list[dict] = []
    for job in all_jobs:
        if not args.include_seen and job["id"] in seen:
            continue
        if not location_matches(job["location"], search_cfg):
            continue
        score, hits = score_job(job, search_cfg)
        if score >= args.min_prefilter:
            job["prefilter_score"] = score
            job["matched_keywords"] = hits
            candidates.append(job)

    candidates.sort(key=lambda j: j["prefilter_score"], reverse=True)
    top = candidates[: args.limit]

    now_iso = datetime.now(timezone.utc).isoformat()
    staged_records = []
    saved_summaries = []

    for job in top:
        short_id = slugify(str(job["id"]).split(":")[-1])[:8]
        slug = slugify(f"{job['company']}-{job['title']}")
        if any(r["slug"] == slug for r in staged_records) or (JOBS_DIR / slug).exists():
            slug = f"{slug[:63]}-{short_id}"

        company_display = safe_filename(job["company"])
        title_display = safe_filename(job["title"])
        jd_filename = f"JD - {company_display} - {title_display}.md"

        record = {
            "id": job["id"],
            "slug": slug,
            "company": job["company"],
            "title": job["title"],
            "location": job["location"],
            "source": job["source"],
            "url": job["url"],
            "jd_file": jd_filename,
            "prefilter_score": job["prefilter_score"],
            "matched_keywords": job["matched_keywords"],
            "fetched_at": now_iso,
            "description": job["description"],
        }
        staged_records.append(record)
        seen[job["id"]] = {"slug": slug, "status": "staged", "fetched_at": now_iso}
        saved_summaries.append(
            {
                "slug": slug,
                "company": job["company"],
                "title": job["title"],
                "location": job["location"],
                "prefilter_score": job["prefilter_score"],
                "url": job["url"],
            }
        )

    STAGING_PATH.parent.mkdir(parents=True, exist_ok=True)
    STAGING_PATH.write_text(json.dumps(staged_records, indent=2), encoding="utf-8")

    SEEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    SEEN_PATH.write_text(json.dumps(seen, indent=2), encoding="utf-8")

    print(
        json.dumps(
            {
                "total_fetched": len(all_jobs),
                "matching_candidates": len(candidates),
                "staged_count": len(saved_summaries),
                "staging_file": str(STAGING_PATH),
                "candidates": saved_summaries,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
