#!/usr/bin/env python3
"""Refresh live public GitHub metrics and daily engineering pulse in README.md."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

OWNER = "ImAlfoitoo"
FEATURED_REPO = "Chanteh"
ROOT = Path(__file__).resolve().parent.parent
README_PATH = ROOT / "README.md"
PULSE_PATH = ROOT / "data" / "pulse.json"

START_MARKER = "<!-- DAILY-PULSE:START -->"
END_MARKER = "<!-- DAILY-PULSE:END -->"

TEHRAN_TZ = dt.timezone(dt.timedelta(hours=3, minutes=30), name="IRST")

ENGINEERING_NOTES = [
    "Rust C-ABI (`cdylib`) + Python `ctypes` keeps core bot orchestration simple while cutting CPU STT latency by 5x–6x and peak RSS below 130 MB.",
    "On 4 GB RAM / 2 vCPU Linux servers, setting `MALLOC_ARENA_MAX=2` plus periodic `malloc_trim(0)` prevents glibc arena fragmentation after ONNX/Whisper workloads.",
    "Cloudflare Workers + D1 atomic SQL updates with idempotency keys eliminate double-spend races on Telegram Mini App wallet and checkout flows.",
    "Always validate Telegram Mini App `initData` via HMAC-SHA256 on the Worker/server and return `Cache-Control: no-store` on HTML entrypoints to prevent WebView cache traps.",
    "Bound `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, and `RAYON_NUM_THREADS` to physical vCPU count so concurrent AI and FFmpeg jobs never thrash the scheduler.",
    "Native lossless optimizers (`pyoxipng` in Rust and `mozjpeg` in C) routinely trim 10%–55% off PNG/JPEG payloads with zero perceptual quality loss.",
    "Serialize transient high-RAM tasks like on-demand `clamscan` behind an async semaphore and evict idle AI models first to keep 4 GB VPS memory headroom predictable.",
    "Prefer keyless, multi-source public metadata pipelines (IMDb JSON-LD, Apple iTunes, Jikan, AniList, Kitsu, Wikidata SPARQL) with strict per-source timeouts and graceful fallbacks.",
    "In SQLite/D1 production services, enable `PRAGMA journal_mode=WAL` once at schema initialization and bound per-connection page cache (`cache_size=-4000`) to cap RAM.",
    "For Telegram Bot API 10.3 Mini Apps, version-gate `setChatMenuButton` and `setMyCommands` inside scheduled maintenance jobs so clients pick up releases without manual resets.",
    "Skip redundant neural denoisers before ASR models that already ship built-in Silero VAD; stacking suppressors degrades quiet Persian speech recognition.",
    "Use multi-stage Dockerfiles (`rust:1-slim-bookworm` -> `python:3.12-slim-bookworm`) so compiled native `.so` libraries ship cleanly with zero compiler toolchain bloat.",
    "Wrap every Pillow `Image.open()` and PyMuPDF `DocumentWriter` handle in explicit context managers and release Win32 handles cleanly before unlinking temp files.",
    "Keep active MCP servers focused (4–6 high-signal servers at once) so tool schemas stay lean, fast, and accurate across long engineering sessions.",
]


def _github_get(path: str, token: str | None) -> Any:
    url = f"https://api.github.com{path}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{OWNER}-Daily-Pulse",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _load_previous_pulse() -> dict[str, Any]:
    if not PULSE_PATH.exists():
        return {}
    try:
        return json.loads(PULSE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _format_commit_date(iso_str: str) -> str:
    if not iso_str:
        return "—"
    return iso_str[:10]


def _sanitize_cell(text: str, max_len: int = 72) -> str:
    cleaned = " ".join((text or "").replace("|", "/").split())
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1].rstrip() + "…"
    return cleaned or "—"


def collect_pulse(now_utc: dt.datetime, token: str | None) -> dict[str, Any]:
    prev = _load_previous_pulse()
    now_tehran = now_utc.astimezone(TEHRAN_TZ)
    day_index = now_tehran.timetuple().tm_yday % len(ENGINEERING_NOTES)

    public_repos = prev.get("public_repos", 2)
    followers = prev.get("followers", 0)
    total_stars = prev.get("total_stars", 0)
    repos_summary = prev.get("repos", [])
    latest_chanteh = prev.get("latest_chanteh_commit", {})
    api_status = "live"

    try:
        user = _github_get(f"/users/{OWNER}", token)
        public_repos = int(user.get("public_repos", public_repos))
        followers = int(user.get("followers", followers))

        raw_repos = _github_get(
            f"/users/{OWNER}/repos?type=owner&sort=pushed&per_page=10", token
        )
        if isinstance(raw_repos, list):
            public_list = [r for r in raw_repos if not r.get("private")]
            total_stars = sum(int(r.get("stargazers_count", 0)) for r in public_list)
            repos_summary = [
                {
                    "name": r.get("name", ""),
                    "language": r.get("language") or "Markdown",
                    "stars": int(r.get("stargazers_count", 0)),
                    "pushed_at": r.get("pushed_at", ""),
                    "url": r.get("html_url", ""),
                }
                for r in public_list
            ]

        commits = _github_get(
            f"/repos/{OWNER}/{FEATURED_REPO}/commits?per_page=1", token
        )
        if isinstance(commits, list) and commits:
            c = commits[0]
            sha = str(c.get("sha", ""))
            commit_obj = c.get("commit", {}) or {}
            msg = str(commit_obj.get("message", "")).splitlines()[0]
            date_iso = (
                (commit_obj.get("committer") or {}).get("date")
                or (commit_obj.get("author") or {}).get("date")
                or ""
            )
            latest_chanteh = {
                "sha": sha[:7],
                "message": msg,
                "date": _format_commit_date(date_iso),
                "url": c.get("html_url")
                or f"https://github.com/{OWNER}/{FEATURED_REPO}/commit/{sha}",
            }
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
        api_status = f"cached ({type(exc).__name__})"

    languages: list[str] = []
    for repo in repos_summary:
        lang = repo.get("language")
        if lang and lang not in languages:
            languages.append(lang)
    if not languages:
        languages = ["Python", "TypeScript", "Rust"]

    return {
        "owner": OWNER,
        "updated_utc": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
        "updated_tehran": now_tehran.strftime("%Y-%m-%d %H:%M IRST"),
        "date_utc": now_utc.strftime("%Y-%m-%d"),
        "api_status": api_status,
        "public_repos": public_repos,
        "followers": followers,
        "total_stars": total_stars,
        "languages": languages,
        "latest_chanteh_commit": latest_chanteh,
        "repos": repos_summary,
        "daily_note": ENGINEERING_NOTES[day_index],
    }


def render_markdown(pulse: dict[str, Any]) -> str:
    chanteh = pulse.get("latest_chanteh_commit") or {}
    if chanteh.get("sha"):
        sha = chanteh["sha"]
        url = chanteh.get("url") or f"https://github.com/{OWNER}/{FEATURED_REPO}"
        msg = _sanitize_cell(chanteh.get("message", ""), 64)
        cdate = chanteh.get("date", "—")
        chanteh_cell = f"[`{sha}`]({url}) · {msg} ({cdate})"
    else:
        chanteh_cell = f"[{OWNER}/{FEATURED_REPO}](https://github.com/{OWNER}/{FEATURED_REPO})"

    langs = " · ".join(pulse.get("languages") or ["Python", "TypeScript", "Rust"])
    repos_count = pulse.get("public_repos", 0)
    stars_count = pulse.get("total_stars", 0)
    tehran_ts = pulse.get("updated_tehran", "—")
    utc_ts = pulse.get("updated_utc", "—")
    note = pulse.get("daily_note", "")

    lines = [
        "| Metric | Live Snapshot |",
        "| --- | --- |",
        f"| **Last Refreshed** | `{tehran_ts}` · `{utc_ts}` |",
        f"| **Public Repositories / Stars** | `{repos_count}` public repos · `{stars_count}` total stars |",
        f"| **Latest `Chanteh` Commit** | {chanteh_cell} |",
        f"| **Active Public Languages** | `{langs}` |",
        f"| **Daily Engineering Note** | {note} |",
        "",
        "<sub>Automatically refreshed daily at 05:30 UTC (09:00 Tehran) via GitHub Actions.</sub>",
    ]
    return "\n".join(lines)


def update_readme(markdown_block: str) -> None:
    content = README_PATH.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}",
        flags=re.DOTALL,
    )
    if not pattern.search(content):
        raise RuntimeError(
            f"Missing {START_MARKER} / {END_MARKER} markers in {README_PATH}"
        )
    replacement = f"{START_MARKER}\n{markdown_block}\n{END_MARKER}"
    updated = pattern.sub(lambda _: replacement, content, count=1)
    README_PATH.write_text(updated, encoding="utf-8", newline="\n")


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    now_utc = dt.datetime.now(dt.timezone.utc)
    pulse = collect_pulse(now_utc, token)

    PULSE_PATH.parent.mkdir(parents=True, exist_ok=True)
    PULSE_PATH.write_text(
        json.dumps(pulse, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    markdown_block = render_markdown(pulse)
    update_readme(markdown_block)
    print(
        f"[pulse] updated {pulse['date_utc']} | repos={pulse['public_repos']} "
        f"stars={pulse['total_stars']} | status={pulse['api_status']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
