"""Check every knowledge-base source URL and record the result honestly in the `verification` field.

    python scripts/check_kb_sources.py            # report only
    python scripts/check_kb_sources.py --write    # update the JSON files

A 2xx/3xx answer marks the record `source_link_checked`; anything else `source_link_failed`. A reachable link
only proves the page exists, not that it supports the record: review failed and changed records by hand.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import date
from pathlib import Path

import httpx

DATA_DIR = Path(__file__).resolve().parents[1] / "app" / "knowledge" / "data"
HEADERS = {"User-Agent": "DocAgent-KB-link-checker/1.0"}


async def check(client: httpx.AsyncClient, sem: asyncio.Semaphore, url: str) -> tuple[str, bool, str]:
    async with sem:
        try:
            r = await client.head(url)
            if r.status_code in (403, 405) or r.status_code >= 400:
                r = await client.get(url)  # some sites refuse HEAD
            return url, r.status_code < 400, str(r.status_code)
        except httpx.HTTPError as exc:
            return url, False, type(exc).__name__


async def main(write: bool) -> None:
    files = sorted(DATA_DIR.glob("*.json"))
    records = {f: json.loads(f.read_text(encoding="utf-8")) for f in files}
    urls = sorted({r["source_url"] for recs in records.values() for r in recs if r.get("source_url")})
    sem = asyncio.Semaphore(8)
    async with httpx.AsyncClient(follow_redirects=True, timeout=15, headers=HEADERS) as client:
        results = {u: (ok, code) for u, ok, code in await asyncio.gather(*(check(client, sem, u) for u in urls))}

    failed = {u: code for u, (ok, code) in results.items() if not ok}
    print(f"{len(urls)} URLs checked, {len(urls) - len(failed)} reachable, {len(failed)} failed")
    for u, code in sorted(failed.items()):
        print(f"  FAILED {code:>22}  {u}")

    if write:
        today = date.today().isoformat()
        for f, recs in records.items():
            for r in recs:
                if r.get("source_url") in results:
                    r["verification"] = "source_link_checked" if results[r["source_url"]][0] else "source_link_failed"
                    r["last_reviewed"] = today
            f.write_text(json.dumps(recs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("verification fields updated")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--write", action="store_true", help="update the JSON files")
    asyncio.run(main(parser.parse_args().write))
