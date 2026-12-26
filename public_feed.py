"""Public index. No personal cache, recipient, credentials or full text is published."""
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree as ET

from crawler import canonical_url, crawl_report_list
from rss_gen import generate_rss
from translate import TranslationFailed, _translate_text

PUBLIC = Path(__file__).resolve().parent / "data" / "jpm_research.xml"


def previous(path):
    if not path.exists():
        return {}
    old = {}
    for item in ET.parse(path).findall("channel/item"):
        url = canonical_url(item.findtext("link"))
        if url and item.findtext("pubDate"):
            old[url] = dict(url=url, date=parsedate_to_datetime(item.findtext("pubDate")).date().isoformat(),
                            title=item.findtext("title"), category=item.findtext("category", "research"))
    return old


def update_public(listing, path=PUBLIC):
    if not listing or not any(a.get("date") for a in listing):
        raise ValueError("没有带日期的文章，保留已发布的订阅")
    old = previous(path)
    merged = dict(old)
    for row in listing:
        url = canonical_url(row.get("url"))
        if not url or not row.get("date"):
            continue
        prior = old.get(url)
        if prior and prior["date"] > row["date"]:
            continue
        if prior and prior["date"] == row["date"] and any('\u4e00' <= c <= '\u9fff' for c in prior["title"]):
            continue
        try:
            title = _translate_text(row["title"])
        except TranslationFailed:
            title = row["title"]
        merged[url] = dict(url=url, date=row["date"], title=title, category=row.get("category") or "research")
    items = sorted(merged.values(), key=lambda a: a["date"], reverse=True)[:60]
    if not items:
        raise ValueError("没有有效研究链接")
    if old != {row["url"]: row for row in items}:
        generate_rss(items, path)
    return len(items)


if __name__ == "__main__":
    print("Published index size", update_public(crawl_report_list(30)))
