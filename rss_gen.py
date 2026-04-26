"""
RSS Feed 生成器
将爬取的 JPM 研报数据生成标准 RSS 2.0 / Atom feed
"""

import os
import logging
from datetime import datetime, timezone
from email.utils import format_datetime

from feedgen.feed import FeedGenerator
from feedgen.ext.base import BaseExtension

logger = logging.getLogger(__name__)

FEED_TITLE = "J.P. Morgan 摩根大通研究报告（中文版）"
FEED_LINK = "https://www.jpmorgan.com/insights/research/reports"
FEED_DESC = "摩根大通全球研究报告每日聚合，自动翻译为中文，适合 Kindle 阅读"
FEED_LANG = "zh-cn"
FEED_AUTHOR = "J.P. Morgan Research"


def generate_rss(articles: list[dict], output_path: str) -> str:
    """
    根据文章列表生成 RSS 2.0 feed 文件
    返回生成的文件路径
    """
    fg = FeedGenerator()
    fg.title(FEED_TITLE)
    fg.link(href=FEED_LINK, rel="alternate")
    fg.description(FEED_DESC)
    fg.language(FEED_LANG)
    fg.managingEditor(f"editor@jpmorgan.com ({FEED_AUTHOR})")

    now = datetime.now(timezone.utc)
    fg.lastBuildDate(now)

    # 按日期排序（最新在前）
    articles_sorted = sorted(
        articles, key=lambda a: a.get("date") or "0000-00-00", reverse=True
    )

    for article in articles_sorted:
        fe = fg.add_entry()

        # 标题：优先用中文翻译版
        category = article.get("category", "")
        title_zh = article.get("title_zh", "")
        title_en = article.get("title", "Untitled")
        title = title_zh if title_zh else title_en

        # 添加分类标签
        if category and category.lower() != "research":
            title = f"[{category.upper()}] {title}"

        fe.title(title)

        # 链接
        url = article.get("url", "")
        fe.link(href=url)

        # 日期
        pub_date = article.get("date", "")
        if pub_date:
            try:
                fe.published(datetime.strptime(pub_date, "%Y-%m-%d").replace(tzinfo=timezone.utc))
            except ValueError:
                pass

        # 作者
        fe.author(name=FEED_AUTHOR, email="research@jpmorgan.com")

        # 唯一 ID
        fe.id(url)

        # 描述 / 摘要：优先中文
        summary_zh = article.get("summary_zh", "")
        summary = summary_zh if summary_zh else article.get("summary", "")
        if summary:
            fe.summary(summary)

        # 正文内容：优先中文翻译版
        content_html_zh = article.get("content_html_zh", "")
        content_html_en = article.get("content_html", "")
        content_html = content_html_zh if content_html_zh else content_html_en
        title_en = article.get("title", "Untitled")
        if content_html:
            # 包装成适合阅读的 HTML（中文版）
            title_display = article.get("title_zh") or article.get("title", "Untitled")
            title_en_display = article.get("title", "")
            styled_content = f"""
            <div style="font-family: Georgia, serif; line-height: 1.8; max-width: 800px; margin: 0 auto;">
                <h1 style="border-bottom: 2px solid #003A70; padding-bottom: 10px; color: #003A70;">
                    {title_display}
                </h1>
                <p style="color: #888; font-size: 0.85em; font-style: italic;">
                    {title_en_display}
                </p>
                <p style="color: #666; font-size: 0.9em;">
                    {pub_date} | {category.upper()} | 
                    <a href="{url}">查看原文 ↗</a>
                </p>
                <div style="margin-top: 20px;">
                    {content_html}
                </div>
                <hr style="margin: 30px 0; border: none; border-top: 1px solid #ddd;" />
                <p style="color: #999; font-size: 0.8em; text-align: center;">
                    来源：J.P. Morgan Global Research | {url}
                </p>
            </div>
            """
            fe.content(content=styled_content, type="html")
        elif summary:
            fe.content(content=summary, type="text")

        # 分类
        if category:
            fe.category(term=category)

    # 确保输出目录存在
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    # 生成 RSS 2.0
    fg.rss_file(output_path)

    logger.info(f"RSS feed generated: {output_path}")
    logger.info(f"Total articles: {len(articles_sorted)}")

    return output_path
