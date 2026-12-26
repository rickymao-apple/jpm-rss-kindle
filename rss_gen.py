"""Produce newest-first RSS and replace an existing feed only after successful parsing."""
from datetime import datetime, timezone
from html import escape
from pathlib import Path
import tempfile
from xml.etree import ElementTree as ET

from feedgen.feed import FeedGenerator

from crawler import LIST_URL, parse_date


def generate_rss(articles, output_path):
    if not articles:
        raise ValueError("拒绝覆盖为空订阅")
    fg = FeedGenerator()
    fg.title("J.P. Morgan 公开研究选读")
    fg.link(href=LIST_URL, rel="alternate")
    fg.description("独立整理的研究文章索引。内容以原文为准。")
    fg.language("zh-CN")
    fg.lastBuildDate(datetime.now(timezone.utc))
    for article in sorted(articles, key=lambda a: parse_date(a.get("date")), reverse=True):
        entry = fg.add_entry(order="append")
        title = article.get("title_zh") or article["title"]
        url = article["url"]
        entry.id(url)
        entry.link(href=url)
        entry.title(title)
        date = parse_date(article.get("date"))
        if date:
            entry.published(datetime.fromisoformat(date).replace(tzinfo=timezone.utc))
        if article.get("category"):
            entry.category(term=article["category"])
        summary = article.get("summary_zh") or article.get("summary") or title
        entry.summary(summary)
        body = article.get("content_html_zh") or article.get("content_html")
        if body:
            entry.content(content=body, type="html")
        else:
            entry.content(content=escape(summary), type="html")
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    xml = fg.rss_str(pretty=True)
    if len(ET.fromstring(xml).findall("channel/item")) != len(articles):
        raise ValueError("订阅条目数异常")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(xml)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return str(path)
