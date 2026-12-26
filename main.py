"""Private incremental reader. Only public_feed.py writes the repository's public feed."""
import argparse
import json
import logging
import os
from pathlib import Path
import sys
import tempfile

from crawler import crawl_report_list, parse_date
from detail_scraper import crawl_details_batch
from kindle import send_to_kindle_via_email, send_webhook_digest
from rss_gen import generate_rss
from translate import translate_articles_batch

DATA_DIR = Path(__file__).resolve().parent / "data"
STATE_FILE = DATA_DIR / "state.json"
ARTICLES_FILE = DATA_DIR / "articles.json"
RSS_OUTPUT = DATA_DIR / "private.xml"


def read_json(path, default):
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as out:
        json.dump(value, out, ensure_ascii=False, indent=2)
    Path(out.name).replace(path)


def deliver(batch):
    email, sender, password = (os.getenv(k) for k in ("KINDLE_EMAIL", "SENDER_EMAIL", "SENDER_PASSWORD"))
    if not all((email, sender, password)):
        logging.error("缺少邮件配置，请检查 KINDLE_EMAIL、SENDER_EMAIL 和 SENDER_PASSWORD")
        return False
    with tempfile.TemporaryDirectory() as folder:
        xml = Path(generate_rss(batch, Path(folder) / "batch.xml")).read_text(encoding="utf-8")
    return send_to_kindle_via_email(xml, email, sender, password,
                                    os.getenv("SMTP_SERVER", "smtp.gmail.com"),
                                    int(os.getenv("SMTP_PORT", "587")))


def sync(args):
    listing = crawl_report_list(args.max)
    if not listing:
        raise RuntimeError("列表为空，未覆盖原有数据")
    if args.list_only:
        if not args.no_translate:
            translate_articles_batch(listing, force=args.re_translate)
        generate_rss(listing, args.output)
        return int(not args.no_translate and any(not a.get("_translated") for a in listing))

    state = read_json(STATE_FILE, {})
    known = {a["url"]: a for a in read_json(ARTICLES_FILE, [])}
    pending = {name: set(state.get(name, [])) for name in ("email_pending", "webhook_pending")}
    changes = set()
    for row in listing:
        url = row["url"]
        old = known.get(url)
        changed = not old or (row.get("date") and row["date"] != parse_date(old.get("date")))
        if changed:
            changes.add(url)
        if changed or args.full:
            known[url] = row.copy()
    if args.full:
        changes.update(a["url"] for a in listing)
    if args.send:
        pending["email_pending"].update(changes)
    if args.webhook:
        pending["webhook_pending"].update(changes)

    def checkpoint():
        save_json(STATE_FILE, {k: sorted(v) for k, v in pending.items()})
        save_json(ARTICLES_FILE, list(known.values()))

    checkpoint()
    missing = [a for a in known.values() if not a.get("content_html")]
    # Try previously missed articles even if they have left the first page.
    if missing:
        missing.sort(key=lambda a: a.get("_attempts", 0))
        batch = missing[:args.max]
        for item in batch:
            item["_attempts"] = item.get("_attempts", 0) + 1
        for item in crawl_details_batch(batch, args.max):
            known[item["url"]] = item
        checkpoint()
    articles = sorted(known.values(), key=lambda a: parse_date(a.get("date")), reverse=True)
    if not args.no_translate:
        translate_articles_batch(articles, force=args.re_translate)
        checkpoint()
    else:
        articles = [{k: v for k, v in a.items() if not k.endswith("_zh")} for a in articles]
    generate_rss(articles, args.output)

    def ready(article):
        return article.get("content_html") and (args.no_translate or article.get("_translated"))

    incomplete = sum(not ready(a) for a in articles)
    if incomplete:
        logging.warning("%d 篇详情或翻译未完成，保留缓存，等待重试", incomplete)
    failed = bool(incomplete)
    for key, enabled, send in (
        ("email_pending", args.send, deliver),
        ("webhook_pending", args.webhook, lambda rows: send_webhook_digest(rows, args.webhook)),
    ):
        if not enabled:
            continue
        rows = [a for a in articles if a["url"] in pending[key] and ready(a)]
        size = min(10, args.max) if key == "webhook_pending" else args.max
        for start in range(0, len(rows), size):
            batch = rows[start:start + size]
            if not send(batch):
                failed = True
                break
            pending[key].difference_update(a["url"] for a in batch)
            checkpoint()
    logging.info("新增或更新 %d 篇，RSS 共 %d 篇", len(changes), len(articles))
    return int(failed)


def main(argv=None):
    parser = argparse.ArgumentParser(description="JPM 公开研究文章 → 本地 RSS / Kindle")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--new-only", action="store_true", help="增量更新（默认）")
    mode.add_argument("--full", action="store_true", help="重新抓取当前列表")
    mode.add_argument("--list-only", action="store_true", help="只预览列表，不改缓存")
    translation = parser.add_mutually_exclusive_group()
    translation.add_argument("--no-translate", action="store_true")
    translation.add_argument("--re-translate", action="store_true")
    parser.add_argument("--max", type=int, default=30)
    parser.add_argument("--send", action="store_true")
    parser.add_argument("--webhook")
    parser.add_argument("--output", type=Path, default=RSS_OUTPUT)
    args = parser.parse_args(argv)
    if not 1 <= args.max <= 100:
        parser.error("--max 应在 1 至 100 之间")
    if args.list_only and (args.send or args.webhook):
        parser.error("列表预览不能同时发送")
    if args.output.resolve() in {Path(DATA_DIR).resolve() / "jpm_research.xml",
                                 Path(STATE_FILE).resolve(), Path(ARTICLES_FILE).resolve()}:
        parser.error("请选择独立的本地 RSS 路径")
    try:
        return sync(args)
    except Exception as exc:
        logging.error("同步失败 (%s) %s", type(exc).__name__, str(exc) if isinstance(exc, RuntimeError) else "")
        return 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main())
