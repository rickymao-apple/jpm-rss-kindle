"""
J.P. Morgan Research Reports Crawler
爬取 JPM 官网研报列表页和详情页，提取标题、日期、摘要、正文
"""

import re
import json
import hashlib
import logging
from datetime import datetime
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

LIST_URL = "https://www.jpmorgan.com/insights/research/reports"
BASE_URL = "https://www.jpmorgan.com"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def fetch_page(url: str, timeout: int = 30) -> BeautifulSoup | None:
    """获取页面并返回 BeautifulSoup 对象"""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout)
        resp.raise_for_status()
        return BeautifulSoup(resp.text, "html.parser")
    except requests.RequestException as e:
        logger.error(f"Failed to fetch {url}: {e}")
        return None


def parse_date(date_str: str) -> str:
    """解析各种日期格式为 ISO 8601 (YYYY-MM-DD)"""
    if not date_str:
        return ""
    date_str = date_str.strip()
    
    # Try common formats
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y",
                "%Y-%m-%d", "%m/%d/%Y", "%B %d %Y"):
        try:
            return datetime.strptime(date_str, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    
    # Try to extract year/month/day with regex
    m = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", date_str)
    if m:
        return f"{m.group(1)}-{m.group(2).zfill(2)}-{m.group(3).zfill(2)}"
    
    logger.warning(f"Could not parse date: {date_str}")
    return date_str


def crawl_report_list() -> list[dict]:
    """
    爬取研报列表页，返回文章信息列表
    每项: {title, url, category, summary, date}
    """
    logger.info("Fetching report list page...")
    soup = fetch_page(LIST_URL)
    if not soup:
        return []

    articles = []

    # JPM 的研报列表页结构：每个研报是一个包含 <a> 链接的容器
    # 尝试多种选择器来匹配页面结构
    article_elements = soup.select("a[href*='/insights/global-research/']")
    
    if not article_elements:
        # 备用选择器
        article_elements = soup.select("a[href*='/insights/']")
    
    seen_urls = set()
    
    for el in article_elements:
        href = el.get("href", "")
        if not href:
            continue
        
        url = href if href.startswith("http") else urljoin(BASE_URL, href)
        
        # 只保留研报类链接
        if "/insights/global-research/" not in url and "/insights/research/" not in url:
            continue
        
        # 跳过重复链接和列表页本身
        if url in seen_urls or url.rstrip("/") == LIST_URL.rstrip("/"):
            continue
        seen_urls.add(url)
        
        # 提取分类
        parts = url.rstrip("/").split("/")
        category = parts[-2] if len(parts) >= 2 else "research"
        
        # 提取标题和摘要
        title = ""
        summary = ""
        date = ""
        
        # 尝试从链接元素本身获取标题
        title_el = el.select_one("h2, h3, h4, [class*='title'], [class*='heading']")
        if title_el:
            title = title_el.get_text(strip=True)
        else:
            title = el.get_text(strip=True).split("Learn more")[0].strip()
        
        # 向上查找父容器获取更多信息
        parent = el.parent
        for _ in range(3):
            if parent is None:
                break
            
            # 尝试获取日期
            if not date:
                date_el = parent.select_one(
                    "time, [class*='date'], [class*='time'], [datetime], [class*='publish']"
                )
                if date_el:
                    date = date_el.get("datetime", "") or date_el.get_text(strip=True)
            
            # 尝试获取摘要
            if not summary:
                p_el = parent.select_one("p, [class*='summary'], [class*='description'], [class*='excerpt']")
                if p_el:
                    summary = p_el.get_text(strip=True)
                    # Remove "Learn more" suffix
                    summary = re.sub(r"\s*Learn more\s*$", "", summary)
            
            parent = parent.parent
        
        # 如果标题太长（可能包含了摘要），截断
        if len(title) > 200:
            summary = title
            title = title[:100].rsplit(" ", 1)[0] + "..."
        
        if title:
            article = {
                "title": title,
                "url": url,
                "category": category,
                "summary": summary,
                "date": parse_date(date),
                "date_raw": date,
                "content_html": "",
                "article_id": hashlib.md5(url.encode()).hexdigest()[:12],
            }
            articles.append(article)
    
    logger.info(f"Found {len(articles)} articles on list page")
    return articles


def crawl_article_detail(article: dict) -> dict:
    """
    爬取单篇研报详情页，提取正文内容
    更新 article 的 date / content_html 字段
    """
    url = article["url"]
    logger.info(f"Fetching article: {article['title'][:50]}...")

    soup = fetch_page(url)
    if not soup:
        return article

    # 提取正文 - JPM 研报详情页的正文通常在 main 或 article 容器中
    content_el = (
        soup.select_one("article")
        or soup.select_one("main")
        or soup.select_one("[class*='content']")
        or soup.select_one("[class*='article-body']")
        or soup.select_one("[role='main']")
    )

    content_html = ""
    if content_el:
        # 移除不需要的元素
        for tag in content_el.select("script, style, nav, footer, header, "
                                      "[class*='share'], [class*='social'], "
                                      "[class*='related'], [class*='sidebar'], "
                                      "[class*='newsletter'], [class*='cookie'], "
                                      "button, [class*='navigation']"):
            tag.decompose()

        content_html = str(content_el)
    else:
        # 回退：提取所有 <p> 标签
        paragraphs = soup.select("main p, article p, .content p")
        if paragraphs:
            content_html = "\n".join(str(p) for p in paragraphs)

    # 如果还没有日期，从详情页提取
    if not article.get("date"):
        date_el = (
            soup.select_one("time")
            or soup.select_one("[class*='date']")
            or soup.select_one("[class*='publish']")
        )
        if date_el:
            raw_date = date_el.get("datetime", "") or date_el.get_text(strip=True)
            article["date"] = parse_date(raw_date)
            article["date_raw"] = raw_date

    article["content_html"] = content_html
    article["crawled_at"] = datetime.now().isoformat()

    return article


def crawl_all_articles(max_articles: int = 50) -> list[dict]:
    """爬取列表 + 所有详情页"""
    articles = crawl_report_list()
    if not articles:
        logger.error("No articles found on list page")
        return []

    # 限制数量
    articles = articles[:max_articles]
    
    logger.info(f"Crawling details for {len(articles)} articles...")
    for i, article in enumerate(articles, 1):
        article = crawl_article_detail(article)
        logger.info(f"  [{i}/{len(articles)}] {article['title'][:50]}")
    
    return articles


if __name__ == "__main__":
    articles = crawl_all_articles(max_articles=5)
    for a in articles:
        print(f"\n--- {a['title']} ---")
        print(f"  URL: {a['url']}")
        print(f"  Date: {a['date']}")
        print(f"  Category: {a['category']}")
        print(f"  Summary: {a['summary'][:100]}...")
        print(f"  Content length: {len(a['content_html'])} chars")
