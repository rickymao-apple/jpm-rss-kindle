"""
翻译模块：使用 MyMemory 免费翻译 API（无需注册，无需 API Key）
- 免费额度：每天 1000 字（匿名），注册后 10000 字/天
- 标题、摘要：直接翻译
- 正文 HTML：提取文字翻译后替换回去

可选升级：腾讯云翻译 API（每月 500 万字免费）
  在环境变量中设置：
    TENCENT_SECRET_ID=你的SecretId
    TENCENT_SECRET_KEY=你的SecretKey
"""

import logging
import time
import re
import os
import json
import requests

logger = logging.getLogger(__name__)

# 可选：腾讯云翻译 API（精度更高，额度更大）
TENCENT_SECRET_ID = os.environ.get("TENCENT_SECRET_ID", "")
TENCENT_SECRET_KEY = os.environ.get("TENCENT_SECRET_KEY", "")


def _translate_mymemory(text: str) -> str:
    """
    MyMemory 免费翻译接口（无需 key）
    https://mymemory.translated.net/doc/spec.php
    """
    url = "https://api.mymemory.translated.net/get"
    params = {
        "q": text,
        "langpair": "en|zh",
    }
    try:
        resp = requests.get(url, params=params, timeout=15)
        data = resp.json()
        translated = data.get("responseData", {}).get("translatedText", "")
        # MyMemory 在超额时会返回 MYMEMORY WARNING，此时回退原文
        if translated and not translated.startswith("MYMEMORY WARNING"):
            return translated
    except Exception as e:
        logger.warning(f"MyMemory translate failed: {e}")
    return None


def _translate_tencent(text: str) -> str:
    """
    腾讯云机器翻译（官方 API，每月 500 万字免费）
    需要设置环境变量 TENCENT_SECRET_ID 和 TENCENT_SECRET_KEY
    """
    if not TENCENT_SECRET_ID or not TENCENT_SECRET_KEY:
        return None

    try:
        import hmac
        import hashlib
        import datetime

        service = "tmt"
        host = "tmt.tencentcloudapi.com"
        region = "ap-guangzhou"
        action = "TextTranslate"
        version = "2018-03-21"

        payload = json.dumps({
            "SourceText": text,
            "Source": "en",
            "Target": "zh",
            "ProjectId": 0
        })

        # TC3-HMAC-SHA256 签名
        timestamp = int(time.time())
        date = datetime.datetime.utcfromtimestamp(timestamp).strftime("%Y-%m-%d")

        cr_headers = "content-type;host;x-tc-action"
        canonical_request = "\n".join([
            "POST",
            "/",
            "",
            f"content-type:application/json\nhost:{host}\nx-tc-action:{action.lower()}\n",
            cr_headers,
            hashlib.sha256(payload.encode("utf-8")).hexdigest()
        ])

        credential_scope = f"{date}/{service}/tc3_request"
        string_to_sign = "\n".join([
            "TC3-HMAC-SHA256",
            str(timestamp),
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()
        ])

        def sign(key, msg):
            return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()

        secret_date = sign(("TC3" + TENCENT_SECRET_KEY).encode("utf-8"), date)
        secret_service = sign(secret_date, service)
        secret_signing = sign(secret_service, "tc3_request")
        signature = hmac.new(secret_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

        authorization = (
            f"TC3-HMAC-SHA256 Credential={TENCENT_SECRET_ID}/{credential_scope}, "
            f"SignedHeaders={cr_headers}, Signature={signature}"
        )

        headers = {
            "Authorization": authorization,
            "Content-Type": "application/json",
            "Host": host,
            "X-TC-Action": action,
            "X-TC-Timestamp": str(timestamp),
            "X-TC-Version": version,
            "X-TC-Region": region,
        }

        resp = requests.post(f"https://{host}", headers=headers, data=payload, timeout=15)
        result = resp.json()
        translated = result.get("Response", {}).get("TargetText", "")
        if translated:
            return translated
    except Exception as e:
        logger.warning(f"Tencent translate failed: {e}")

    return None


def _translate_text(text: str) -> str:
    """
    翻译单段文字：优先腾讯云，回退 MyMemory
    """
    if not text or not text.strip():
        return text

    # 如果已经是中文（超过 30% 中文字符），跳过
    chinese_chars = sum(1 for c in text if '\u4e00' <= c <= '\u9fff')
    if len(text) > 0 and chinese_chars / len(text) > 0.3:
        return text

    # 文字过长则分段（MyMemory 每次限制 500 字）
    if len(text) > 450:
        chunks = []
        sentences = re.split(r'(?<=[.!?])\s+', text)
        current = ""
        for s in sentences:
            if len(current) + len(s) > 400:
                if current:
                    chunks.append(current.strip())
                current = s
            else:
                current = (current + " " + s).strip()
        if current.strip():
            chunks.append(current.strip())

        results = []
        for chunk in chunks:
            translated = _translate_text(chunk)
            results.append(translated)
            time.sleep(0.3)
        return " ".join(results)

    # 先试腾讯云（如果配置了）
    if TENCENT_SECRET_ID:
        result = _translate_tencent(text)
        if result:
            return result

    # 回退 MyMemory
    result = _translate_mymemory(text)
    if result:
        return result

    # 全部失败，返回原文
    return text


def translate_html_content(html: str) -> str:
    """
    翻译 HTML 正文：只翻译文字节点，保留 HTML 结构
    策略：用正则提取 >文字< 之间的文本块，逐一翻译后替换
    """
    if not html:
        return html

    def replace_text(m):
        text = m.group(1)
        # 判断是否值得翻译（有实质英文内容，至少8个英文字母）
        if len(re.sub(r'[^a-zA-Z]', '', text)) < 8:
            return m.group(0)
        translated = _translate_text(text)
        time.sleep(0.2)  # 避免限流
        return m.group(0).replace(text, translated, 1)

    result = re.sub(r'>([^<]{8,})<', replace_text, html)
    return result


def translate_article(article: dict) -> dict:
    """翻译单篇文章的标题、摘要、正文"""
    if article.get("_translated"):
        return article

    title = article.get("title", "")
    logger.info(f"Translating: {title[:60]}...")

    # 翻译标题
    if title:
        t = _translate_text(title)
        if t and t != title:
            article["title_zh"] = t
        time.sleep(0.3)

    # 翻译摘要
    summary = article.get("summary", "")
    if summary:
        t = _translate_text(summary)
        if t and t != summary:
            article["summary_zh"] = t
        time.sleep(0.3)

    # 翻译正文 HTML
    content_html = article.get("content_html", "")
    if content_html and len(content_html) > 100:
        article["content_html_zh"] = translate_html_content(content_html)

    article["_translated"] = True
    return article


def translate_articles_batch(articles: list[dict], force: bool = False) -> list[dict]:
    """批量翻译文章（增量：跳过已翻译的）"""
    to_translate = []
    for a in articles:
        if force:
            a.pop("_translated", None)
            a.pop("title_zh", None)
            a.pop("summary_zh", None)
            a.pop("content_html_zh", None)
        if not a.get("_translated"):
            to_translate.append(a)

    if not to_translate:
        logger.info("All articles already translated.")
        return articles

    logger.info(f"Translating {len(to_translate)} articles...")
    backend = "Tencent Cloud" if TENCENT_SECRET_ID else "MyMemory (free)"
    logger.info(f"Backend: {backend}")

    for i, article in enumerate(to_translate):
        translate_article(article)
        time.sleep(0.5)
        logger.info(f"  [{i+1}/{len(to_translate)}] {article.get('title_zh') or article.get('title','')[:50]}")

    return articles
