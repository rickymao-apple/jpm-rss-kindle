"""Missing or failed article bodies remain eligible for the next incremental run."""
import logging
from datetime import datetime, timezone

from crawler import browser_page, canonical_url, open_page, parse_detail


def crawl_details_batch(articles, max_articles=50):
    if not articles:
        return articles
    with browser_page() as page:
        for article in articles[:max_articles]:
            url = canonical_url(article.get('url'))
            if not url:
                continue
            try:
                open_page(page, url)
                page.locator('#main .cmp-text p, main p, [role=main] p, article p').first.wait_for(
                    state='attached', timeout=12000)
                date, content = parse_detail(page.content())
                if not content:
                    raise ValueError("missing article body")
                article['content_html'] = content
                article['date'] = article.get('date') or date
                article['crawled_at'] = datetime.now(timezone.utc).isoformat()
                for key in ('content_html_zh', '_translated', '_translation_version'):
                    article.pop(key, None)
            except Exception as exc:
                logging.warning("详情待重试 %s (%s)", url, type(exc).__name__)
    return articles
