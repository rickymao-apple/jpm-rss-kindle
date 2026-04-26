"""
JPM Research → RSS → Kindle
主流程：
1. Playwright 抓取研报列表
2. 批量抓取详情页（日期+正文）
3. 增量更新（只处理新文章）
4. 生成 RSS 2.0 / Atom feed
5. 推送到 Kindle 邮箱

用法:
  python main.py                    # 抓取 + 生成 RSS
  python main.py --send             # 抓取 + 生成 RSS + 推送 Kindle
  python main.py --new-only         # 仅增量更新
  python main.py --max 10           # 限制抓取数量
  python main.py --full             # 全量抓取所有文章（包括详情）
"""

import argparse
import json
import os
import subprocess
import sys
import logging
from datetime import datetime

from crawler import parse_date
from rss_gen import generate_rss
from kindle import send_to_kindle_via_email, send_webhook_digest
from detail_scraper import crawl_details_batch
from translate import translate_articles_batch

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
RSS_OUTPUT = os.path.join(DATA_DIR, "jpm_research.xml")
STATE_FILE = os.path.join(DATA_DIR, "state.json")
ARTICLES_FILE = os.path.join(DATA_DIR, "articles.json")

NODE_BIN = "/Users/ricky/.workbuddy/binaries/node/versions/22.12.0/bin/node"
NODE_PATH = "/Users/ricky/.workbuddy/binaries/node/workspace/node_modules"


def run_list_scraper() -> list[dict]:
    """调用 Node.js scraper 抓取列表页"""
    scraper_path = os.path.join(BASE_DIR, "scraper.js")
    env = {
        "PATH": f"/Users/ricky/.workbuddy/binaries/node/versions/22.12.0/bin:/usr/bin:/bin",
        "NODE_PATH": NODE_PATH,
        "HOME": os.environ.get("HOME", "/Users/ricky"),
    }

    logger.info("Fetching article list from JPM...")
    result = subprocess.run(
        [NODE_BIN, scraper_path],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=120,
        env=env,
    )

    stdout = result.stdout.decode("utf-8", errors="replace")
    stderr = result.stderr.decode("utf-8", errors="replace")

    if result.returncode != 0:
        logger.error(f"List scraper failed:\n{stderr}")
        return []

    # 解析 JSON
    stdout = stdout.strip()
    try:
        articles = json.loads(stdout)
        if isinstance(articles, list) and len(articles) > 0:
            return articles
    except json.JSONDecodeError:
        pass

    logger.error(f"Could not parse list output. stdout len={len(stdout)}")
    return []


def load_state() -> dict:
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"seen_urls": [], "last_run": ""}


def save_state(state: dict):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)


def load_articles() -> list[dict]:
    if os.path.exists(ARTICLES_FILE):
        with open(ARTICLES_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_articles(articles: list[dict]):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(ARTICLES_FILE, "w", encoding="utf-8") as f:
        json.dump(articles, f, indent=2, ensure_ascii=False)


def run_full(max_articles: int = 30, fetch_details: bool = True) -> list[dict]:
    """全量抓取"""
    articles = run_list_scraper()
    if not articles:
        return []

    articles = articles[:max_articles]

    if fetch_details:
        articles = crawl_details_batch(articles, max_articles)

    save_articles(articles)

    state = load_state()
    state["seen_urls"] = list({a["url"] for a in articles})
    state["last_run"] = datetime.now().isoformat()
    save_state(state)

    return articles


def run_incremental(max_articles: int = 30) -> list[dict]:
    """增量更新：只处理新文章"""
    state = load_state()
    seen = set(state.get("seen_urls", []))
    logger.info(f"Known articles: {len(seen)}")

    all_list = run_list_scraper()
    if not all_list:
        return []

    new_articles = [a for a in all_list if a["url"] not in seen]
    logger.info(f"New articles: {len(new_articles)} / {len(all_list)}")

    if not new_articles:
        # 即使没有新文章，也返回历史数据用于生成 RSS
        return load_articles()

    new_articles = new_articles[:max_articles]

    # 抓取新文章的详情
    new_articles = crawl_details_batch(new_articles, max_articles)

    # 合并到历史数据
    existing = load_articles()
    url_map = {a["url"]: a for a in existing}
    for a in new_articles:
        url_map[a["url"]] = a  # 覆盖旧版本

    all_articles = list(url_map.values())

    # 按日期排序
    all_articles.sort(key=lambda x: x.get("date") or "0000-00-00", reverse=True)

    save_articles(all_articles)

    state["seen_urls"] = list({a["url"] for a in all_articles})
    state["last_run"] = datetime.now().isoformat()
    save_state(state)

    return all_articles


def main():
    parser = argparse.ArgumentParser(
        description="J.P. Morgan Research → RSS → Kindle",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
环境变量（用于 Kindle 推送）:
  KINDLE_EMAIL     你的 Kindle 邮箱 (xxx@kindle.com)
  SENDER_EMAIL     发件邮箱 (需要加入 Kindle 白名单)
  SENDER_PASSWORD  发件邮箱密码/App Password
  SMTP_SERVER      SMTP 服务器 (默认: smtp.gmail.com)
  SMTP_PORT        SMTP 端口 (默认: 587)
""",
    )
    parser.add_argument("--send", action="store_true", help="推送到 Kindle")
    parser.add_argument("--max", type=int, default=30, help="最大抓取文章数")
    parser.add_argument("--new-only", action="store_true", help="仅增量更新（推荐）")
    parser.add_argument("--full", action="store_true", help="全量抓取（含详情页正文）")
    parser.add_argument("--list-only", action="store_true", help="仅抓取列表（不含详情）")
    parser.add_argument("--no-translate", action="store_true", help="跳过翻译（保留英文）")
    parser.add_argument("--re-translate", action="store_true", help="强制重新翻译所有文章")
    parser.add_argument("--webhook", type=str, help="Webhook URL 发送摘要通知")
    parser.add_argument("--output", type=str, default=RSS_OUTPUT, help="RSS 输出路径")
    args = parser.parse_args()

    # 抓取
    if args.new_only:
        articles = run_incremental(max_articles=args.max)
    elif args.list_only:
        articles = run_list_scraper()
        articles = articles[: args.max]
    else:
        articles = run_full(
            max_articles=args.max, fetch_details=args.full
        )

    if not articles:
        logger.error("No articles fetched. Check your network.")
        sys.exit(1)

    logger.info(f"Total articles: {len(articles)}")

    # 翻译（默认开启，--no-translate 跳过）
    if not args.no_translate:
        logger.info("Translating articles to Chinese...")
        articles = translate_articles_batch(articles, force=args.re_translate)
        # 翻译后保存（缓存翻译结果）
        save_articles(articles)

    # 生成 RSS
    rss_path = generate_rss(articles, args.output)
    logger.info(f"RSS saved to: {rss_path}")

    # Kindle 推送
    if args.send:
        kindle_email = os.environ.get("KINDLE_EMAIL", "")
        sender_email = os.environ.get("SENDER_EMAIL", "")
        sender_password = os.environ.get("SENDER_PASSWORD", "")
        smtp_server = os.environ.get("SMTP_SERVER", "smtp.gmail.com")
        smtp_port = int(os.environ.get("SMTP_PORT", "587"))

        if not all([kindle_email, sender_email, sender_password]):
            logger.error(
                "Missing email config. Set environment variables:\n"
                "  export KINDLE_EMAIL=xxx@kindle.com\n"
                "  export SENDER_EMAIL=your@gmail.com\n"
                "  export SENDER_PASSWORD=your-app-password\n"
            )
        else:
            with open(rss_path, "r", encoding="utf-8") as f:
                rss_content = f.read()

            success = send_to_kindle_via_email(
                rss_content=rss_content,
                kindle_email=kindle_email,
                sender_email=sender_email,
                sender_password=sender_password,
                smtp_server=smtp_server,
                smtp_port=smtp_port,
            )
            if success:
                logger.info("✅ Kindle push successful!")
            else:
                logger.error("❌ Kindle push failed.")

    # Webhook
    if args.webhook:
        send_webhook_digest(articles[:10], args.webhook)

    logger.info("✅ Done!")


if __name__ == "__main__":
    main()
