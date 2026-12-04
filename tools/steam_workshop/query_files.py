#!/usr/bin/env python3
"""Steam Workshop enumeration via IPublishedFileService/QueryFiles (ARACHNE-HACK).

No auth needed for enumeration. Returns workshop items for an app (GMod 4000,
SFM 1840, ...). The file_url field points directly at the .gma on Steam CDN.

Usage:
  query_files.py <appid> [max_items] [search_text]
"""
from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request

API = ("https://api.steampowered.com/IPublishedFileService/QueryFiles/v1/"
       "?format=json")


def query(appid: int, page: int = 1, num_per_page: int = 100,
         search_text: str = "", filetype: int = 0, cache_max_age: int = 0):
    params = {
        "appid": appid,
        "page": page,
        "numperpage": num_per_page,
        "return_vote_data": "false",
        "return_tags": "true",
        "return_kv_tags": "false",
        "return_previews": "false",
        "return_children": "false",
        "return_short_description": "true",
        "return_for_sale_data": "false",
        "filetype": filetype,
        "match_all_tags": "false",
        "requiredtags": "",
        "excludedtags": "",
    }
    if search_text:
        params["search_text"] = search_text
    url = API + "&" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "arachne/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def main():
    appid = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
    max_items = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    search = sys.argv[3] if len(sys.argv) > 3 else ""
    got = 0
    page = 1
    while got < max_items:
        d = query(appid, page=page, num_per_page=min(100, max_items - got),
                  search_text=search)
        details = d.get("response", {}).get("publishedfiledetails", [])
        if not details:
            break
        for it in details:
            if got >= max_items:
                break
            got += 1
            print(json.dumps({
                "id": it.get("publishedfileid"),
                "title": it.get("title", "")[:80],
                "url": it.get("file_url"),
                "size": it.get("file_size"),
                "time": it.get("time_created"),
            }, ensure_ascii=False))
        total = d.get("response", {}).get("total", "?")
        print(f"-- page {page} (total in index: {total}, got {got})",
              file=sys.stderr)
        page += 1
        time.sleep(1.0)  # polite: 1 rps


if __name__ == "__main__":
    main()
