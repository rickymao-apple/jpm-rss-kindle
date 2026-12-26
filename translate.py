"""Translate in bounded chunks. Never cache a failed provider response as a translation."""
from bs4 import BeautifulSoup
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
        resp.raise_for_status()
        data = resp.json()
        if str(data.get('responseStatus', 200)) != '200' or data.get('quotaFinished'):
            return None
        translated = data.get("responseData", {}).get("translatedText", "")
        # MyMemory 在超额时会返回 MYMEMORY WARNING，此时回退原文
        if translated and not translated.startswith("MYMEMORY WARNING"):
            return translated
    except Exception as e:
        logger.warning("MyMemory unavailable (%s)", type(e).__name__)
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
        logger.warning("Tencent unavailable (%s)", type(e).__name__)

    return None


def chunks(text, limit=450):
    """Respect the provider's byte limit even for a single unbroken word."""
    while text:
        n = len(text[:limit].encode("utf-8")[:limit].decode("utf-8", errors="ignore"))
        if not n:
            raise ValueError("chunk size too small")
        if n < len(text):
            cut = max(text.rfind(sep, 0, n) for sep in (" ", "\n", "\t"))
            if cut > n // 2:
                n = cut + 1
        yield text[:n]
        text = text[n:]


class TranslationFailed(Exception):
    pass


def _translate_text(text):
    if not text.strip() or not re.search("[a-zA-Z]", text):
        return text
    translated = []
    for piece in chunks(text):
        if not piece.strip():
            translated.append(piece)
            continue
        result = _translate_tencent(piece) if TENCENT_SECRET_ID else None
        result = result or _translate_mymemory(piece)
        if not isinstance(result, str) or not result.strip():
            raise TranslationFailed()
        translated.append(result.strip() + (" " if piece[-1].isspace() else ""))
        time.sleep(0.2)
    return "".join(translated).strip()


def translate_html_content(html, cache=None):
    soup = BeautifulSoup(html, "html.parser")
    cache = {} if cache is None else cache
    for node in list(soup.find_all(string=True)):
        text = str(node)
        if node.parent.name in ("script", "style") or not re.search("[a-zA-Z]", text):
            continue
        if text not in cache:
            cache[text] = _translate_text(text)
        node.replace_with(cache[text])
    return str(soup)


def translate_article(article):
    if article.get("_translated") and article.get("_translation_version") == 2:
        return article
    if article.get("_translation_version") != 2:
        # Old caches marked even empty or failed responses as complete.
        for key in ("title_zh", "summary_zh", "content_html_zh"):
            article.pop(key, None)
        article["_translation_version"] = 2
    article["_translated"] = False
    try:
        for name in ("title", "summary", "content_html"):
            source = article.get(name)
            target = name + "_zh"
            if not source or article.get(target):
                continue
            if name == "content_html":
                article[target] = translate_html_content(source, article.setdefault("_paragraphs", {}))
                article.pop("_paragraphs", None)
            else:
                article[target] = _translate_text(source)
        article["_translated"] = True
    except TranslationFailed:
        logger.warning("翻译未完成，下次继续 %s", article.get("url", ""))
    return article


def translate_articles_batch(articles, force=False):
    for article in articles:
        if force:
            for key in ("_translated", "_paragraphs", "_translation_version"):
                article.pop(key, None)
        translate_article(article)
    return articles
