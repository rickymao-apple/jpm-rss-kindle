"""Read public research listings and articles with one Python Playwright installation."""
from contextlib import contextmanager
from datetime import datetime
from html import escape
import json
import re
import sys
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

BASE_URL = "https://www.jpmorgan.com"
LIST_URL = BASE_URL + "/insights/research"
CARDS = 'li.article-card a[href*="/insights/"], .card-title, .dynamic-grid__title-date a'
MORE = re.compile(r"load more(?: content)?", re.I)


class ScrapeError(RuntimeError):
    pass


def canonical_url(href):
    parts = urlsplit(urljoin(BASE_URL, href or ""))
    path = parts.path.rstrip("/")
    if (parts.netloc.lower() != "www.jpmorgan.com" or parts.scheme != "https"
            or not re.fullmatch(r"/insights/(?:global-research|research)/[\w./%-]+", path)
            or path.endswith("/reports")):
        return ""
    return BASE_URL + path


def parse_date(value):
    value = " ".join((value or "").split())
    for fmt in ("%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y",
                "%m/%d/%Y", "%B %d %Y"):
        try:
            return datetime.strptime(value[:10] if fmt == "%Y-%m-%d" else value, fmt).date().isoformat()
        except ValueError:
            pass
    return ""


def clean(node):
    return " ".join(node.stripped_strings).replace("\uf105", "").strip() if node else ""


def parse_listing(html):
    soup = BeautifulSoup(html, "html.parser")
    items = {}
    for node in soup.select('.dynamic-grid__title-date a, li.article-card a[href], '
                            'a.card-headline, .card-title, article h3 a, #main h3 a'):
        link = node if node.name == 'a' else node.find_parent("a") or node.find("a")
        url = canonical_url(link.get("href")) if link else ""
        title = clean(node)
        if not url or not title or re.fullmatch(r"(read|learn) more.*", title, re.I):
            continue
        box = node.find_parent(["li", "article"]) or node.find_parent(class_=["inner-container", "card"]) or link.parent
        dt = box.select_one("time, [datetime], .dynamic-grid__date, .date, [class*='publish']")
        date = parse_date(dt.get("datetime") or clean(dt)) if dt else ""
        if not date:
            date = next((v for p in box.select("p,span") if (v := parse_date(clean(p)))), "")
        desc = clean(box.select_one(".dynamic-grid__desc, .card-text, .description, .summary"))
        if not desc:
            desc = next((clean(p) for p in box.select("p") if len(clean(p)) > 55), "")
        if url not in items or (date and not items[url]["date"]) or (desc and not items[url]["summary"]):
            items[url] = dict(url=url, title=title, date=date, category=url.split("/")[-2],
                              summary=desc[:700])
    return sorted(items.values(), key=lambda a: a["date"], reverse=True)


def parse_detail(html):
    soup = BeautifulSoup(html, "html.parser")
    root = soup.select_one("#main, main, [role=main]") or soup.select_one("article")
    if not root:
        return "", ""
    dt = soup.select_one('meta[property="article:published_time"], time[datetime]')
    date = parse_date(dt.get("content") or dt.get("datetime")) if dt else ""
    if not date:
        date = next((v for p in root.select("p,time") if (v := parse_date(clean(p)))), "")
    for el in root.select("nav,footer,header,aside,script,style,form,button,.article-card,"
                          "[class*='newsletter'],[class*='related'],.cmp-article-side-panel-container"):
        el.decompose()
    blocks = []
    for el in root.select("h2,h3,p,li"):
        if el.name == "li" and el.find(["p", "li"]):
            continue
        text = clean(el)
        if not text or parse_date(text) or text.casefold() in {"read more", "global research"}:
            continue
        if text.casefold() in {"related insights", "related research", "disclosures", "important disclosures"}:
            break
        tag = el.name if el.name in ("h2", "h3") else "p"
        blocks.append(f"<{tag}>{escape(text)}</{tag}>")
    content = "\n".join(blocks)
    return date, content if len(content) >= 200 else ""


@contextmanager
def browser_page():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=True)
        except Exception as exc:
            raise ScrapeError("请在项目虚拟环境执行 python -m playwright install chromium") from exc
        try:
            yield browser.new_page()
        finally:
            browser.close()


def open_page(page, url):
    response = page.goto(url, wait_until="domcontentloaded", timeout=45000)
    if not response or not response.ok or urlsplit(page.url).netloc != "www.jpmorgan.com":
        raise ScrapeError(f"无法读取公开页面 {url}")


def collect_listing(page, limit):
    from playwright.sync_api import TimeoutError as WaitExpired
    open_page(page, LIST_URL)
    try:
        page.locator(CARDS).first.wait_for(state="attached", timeout=15000)
    except WaitExpired as exc:
        raise ScrapeError("最新研报列表未加载，保留上次订阅文件") from exc
    items = parse_listing(page.content())
    if not items:
        raise ScrapeError("官网未匹配到文章，请检查页面结构")
    for _ in range(20):
        if len(items) >= limit:
            break
        more = page.get_by_role("button", name=MORE).first
        if not more.is_visible() or not more.is_enabled():
            break
        count = page.locator(CARDS).count()
        more.click(timeout=8000)
        try:
            page.wait_for_function(
                "([selector,count]) => document.querySelectorAll(selector).length > count",
                arg=[CARDS, count], timeout=12000)
        except WaitExpired as exc:
            raise ScrapeError("翻页未返回新文章，保留上次订阅文件") from exc
        updated = parse_listing(page.content())
        if len(updated) <= len(items):
            break
        items = updated
    return items[:limit]


def crawl_report_list(limit=30):
    with browser_page() as page:
        return collect_listing(page, limit)


if __name__ == "__main__":
    print(json.dumps(crawl_report_list(int(sys.argv[1]) if len(sys.argv) > 1 else 30), ensure_ascii=False))
