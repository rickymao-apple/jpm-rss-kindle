"""
JPM Research Detail Scraper
使用 Playwright 批量渲染抓取详情页，提取日期和正文
"""

import json
import sys
import subprocess
import logging
from datetime import datetime

from crawler import parse_date

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

NODE_BIN = "/Users/ricky/.workbuddy/binaries/node/versions/22.12.0/bin/node"
NODE_PATH = "/Users/ricky/.workbuddy/binaries/node/workspace/node_modules"


def crawl_details_batch(articles: list[dict], max: int = 50) -> list[dict]:
    """
    批量抓取详情页的日期和正文
    通过 Node.js 脚本并行抓取
    """
    urls = [a["url"] for a in articles[:max]]
    if not urls:
        return articles

    logger.info(f"Crawling {len(urls)} detail pages...")

    # 将 URL 列表传入 Node.js 脚本
    urls_json = json.dumps(urls)
    script = f"""
const {{ chromium }} = require('playwright');
const urls = {urls_json};

(async () => {{
    const browser = await chromium.launch({{
        headless: true,
        args: ['--no-sandbox', '--disable-setuid-sandbox']
    }});
    const results = {{}};
    
    try {{
        const context = await browser.newContext({{
            userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36',
        }});

        // 并发抓取（限制并发数避免被封）
        const concurrency = 5;
        const batches = [];
        for (let i = 0; i < urls.length; i += concurrency) {{
            batches.push(urls.slice(i, i + concurrency));
        }}

        for (let b = 0; b < batches.length; b++) {{
            const batch = batches[b];
            const promises = batch.map(async (url) => {{
                try {{
                    const page = await context.newPage();
                    await page.goto(url, {{ waitUntil: 'domcontentloaded', timeout: 30000 }});
                    await page.waitForTimeout(2000);

                    const data = await page.evaluate(() => {{
                        let date = '';
                        let contentHtml = '';

                        // 查找日期
                        const timeEl = document.querySelector('time, [class*="date"], [class*="publish"], [datetime]');
                        if (timeEl) {{
                            date = timeEl.getAttribute('datetime') || timeEl.textContent.trim();
                        }}
                        
                        // 如果没找到，尝试从文本中提取
                        if (!date) {{
                            const body = document.body.innerText;
                            const m = body.match(/((?:January|February|March|April|May|June|July|August|September|October|November|December)\\s+\\d{{1,2}},?\\s+\\d{{4}})/i);
                            if (m) date = m[1];
                        }}

                        // 查找正文 - JPM 使用 AEM CMS，正文在 .aem-Grid > .responsivegrid（非header/footer）
                        let contentEl = null;
                        const gridChildren = document.querySelectorAll('.aem-Grid--12 > .responsivegrid');
                        for (const gc of gridChildren) {{
                            const cls = gc.className || '';
                            if (cls.includes('header') || cls.includes('footer')) continue;
                            if (gc.innerText.length > 200) {{
                                contentEl = gc;
                                break;
                            }}
                        }}
                        if (!contentEl) {{
                            contentEl = document.querySelector('article, main, [class*="article-body"], [role="main"]');
                        }}
                        if (contentEl) {{
                            const clone = contentEl.cloneNode(true);
                            clone.querySelectorAll('script, style, nav, footer, header, button, [class*="share"], [class*="social"], [class*="related"], [class*="sidebar"], [class*="newsletter"], [class*="cookie"], [class*="navigation"], [class*="col-actions"], [class*="header"]').forEach(el => el.remove());
                            contentHtml = clone.innerHTML;
                        }} else {{
                            const ps = document.querySelectorAll('main p, article p, .content p');
                            if (ps.length) contentHtml = Array.from(ps).map(p => p.outerHTML).join('\\n');
                        }}

                        return {{ date, contentHtml }};
                    }});

                    await page.close();
                    return {{ url, ...data }};
                }} catch (e) {{
                    return {{ url, date: '', contentHtml: '', error: e.message }};
                }}
            }});

            const batchResults = await Promise.all(promises);
            batchResults.forEach(r => {{ results[r.url] = r; }});
            console.error(`  Batch ${{b + 1}}/${{batches.length}} done`);
        }}
    }} finally {{
        await browser.close();
    }}
    
    console.log(JSON.stringify(results));
}})();
"""

    try:
        result = subprocess.run(
            [NODE_BIN, "-e", script],
            capture_output=True,
            text=True,
            timeout=300,
            env={
                "PATH": f"/Users/ricky/.workbuddy/binaries/node/versions/22.12.0/bin:/usr/bin:/bin",
                "NODE_PATH": NODE_PATH,
                "HOME": "/Users/ricky",
            },
        )

        if result.returncode != 0:
            logger.error(f"Detail scraper failed: {result.stderr}")
            return articles

        # 解析输出（stdout 是 JSON）
        stdout = result.stdout.strip()
        # 可能有多行输出，取最后一行 JSON
        for line in reversed(stdout.split("\n")):
            line = line.strip()
            if line.startswith("{"):
                detail_data = json.loads(line)
                break
        else:
            detail_data = {}

        # 合并数据
        updated = 0
        for article in articles:
            url = article["url"]
            if url in detail_data:
                detail = detail_data[url]
                if detail.get("date") and not article.get("date"):
                    article["date"] = parse_date(detail["date"])
                    article["date_raw"] = detail["date"]
                    updated += 1
                if detail.get("contentHtml"):
                    article["content_html"] = detail["contentHtml"]
                    article["crawled_at"] = datetime.now().isoformat()

        logger.info(f"Updated {updated} articles with dates and content")
        return articles

    except subprocess.TimeoutExpired:
        logger.error("Detail scraper timed out")
        return articles
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse detail scraper output: {e}")
        return articles


if __name__ == "__main__":
    # 测试：先获取列表，再抓详情
    import os
    list_file = "/tmp/jpm_stdout.txt"
    if os.path.exists(list_file):
        with open(list_file) as f:
            articles = json.load(f)
        
        # 只测试前3篇
        articles = crawl_details_batch(articles[:3])
        for a in articles:
            print(f"\n--- {a['title']} ---")
            print(f"  Date: {a.get('date', 'N/A')}")
            print(f"  Content length: {len(a.get('content_html', ''))} chars")
    else:
        print("Run scraper.js first to get article list")
