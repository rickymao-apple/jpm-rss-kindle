# 📰 JPM Research → RSS → Kindle

> 每天自动爬取摩根大通最新研究报告，翻译成中文，生成 RSS 推送到 Kindle。

[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white)](https://python.org)
[![Node.js](https://img.shields.io/badge/Node.js-22+-339933?style=flat-square&logo=node.js&logoColor=white)](https://nodejs.org)
[![Playwright](https://img.shields.io/badge/Playwright-scraping-45ba4b?style=flat-square&logo=playwright&logoColor=white)](https://playwright.dev)
[![RSS](https://img.shields.io/badge/RSS-2.0-f26522?style=flat-square&logo=rss&logoColor=white)](https://www.rssboard.org/rss-specification)
[![Helped by AI](https://img.shields.io/badge/Helped%20by-AI-blueviolet?style=flat-square)](#)

---

## 为什么做这个

摩根大通每天发布大量全球宏观、行业、公司研究报告，质量非常高，但有几个问题：

- 网站需要账号登录，阅读体验差
- 内容全英文，读起来费时费力
- 没有办法订阅到 Kindle，碎片时间无法利用

所以我做了这个工具：**全自动爬取 → 中文翻译 → 生成 RSS → 推送 Kindle**，每天早上 8 点自动运行，醒来 Kindle 里已经有当天的新报告了。

---

## 工作原理

```
每天 08:00 (cron)
    │
    ▼
┌─────────────────┐
│  Playwright 爬虫 │  ← 抓取研报列表页（处理 JS 渲染）
│  scraper.js      │
└────────┬────────┘
         │ 文章列表 (title, url, date)
         ▼
┌─────────────────┐
│  详情爬虫        │  ← 批量抓取每篇正文（增量，只处理新文章）
│  detail_scraper  │
└────────┬────────┘
         │ 完整文章数据
         ▼
┌─────────────────┐
│  翻译模块        │  ← MyMemory 免费 API / 腾讯云翻译
│  translate.py    │    标题 + 摘要 + 全文 HTML
└────────┬────────┘
         │ 中文内容
         ▼
┌─────────────────┐
│  RSS 生成器      │  ← 生成标准 RSS 2.0 文件
│  rss_gen.py      │    按日期排序，最新文章在前
└────────┬────────┘
         │ jpm_research.xml
         ▼
┌─────────────────┐
│  GitHub Pages    │  ← git push 自动发布到公网
│  jpm-rss-feed    │    固定 URL，永久可访问
└────────┬────────┘
         │ 公网 RSS 链接
         ▼
┌─────────────────┐
│  Kindle / 阅读器 │  ← WHERE MY LIFE / Kindle 订阅
└─────────────────┘
```

---

## 功能特性

- **增量更新** — 只处理新文章，不重复爬取，节省时间和 API 额度
- **自动翻译** — 标题、摘要、全文全部翻译为中文，支持 MyMemory（免费）或腾讯云翻译（精度更高）
- **标准 RSS 2.0** — 兼容所有 RSS 阅读器（Kindle、Reeder、Inoreader 等）
- **GitHub Pages 托管** — 自动 push XML 文件，公网永久可访问
- **定时免维护** — 配置一次 cron，之后每天全自动运行

---

## 快速开始

### 1. 安装依赖

```bash
# Python 依赖
pip install requests beautifulsoup4 feedgen

# Node.js 依赖（Playwright 爬虫）
npm install playwright
npx playwright install chromium
```

### 2. 配置翻译（可选，提升翻译质量）

```bash
# 不配置也能用（使用 MyMemory 免费接口）
# 如需更高质量，配置腾讯云翻译（每月 500 万字免费）
export TENCENT_SECRET_ID="你的SecretId"
export TENCENT_SECRET_KEY="你的SecretKey"
```

### 3. 手动运行

```bash
# 抓取最新研报并生成 RSS
python main.py --new-only --max 30

# 全量抓取（第一次运行）
python main.py --full

# 抓取 + 推送到 Kindle 邮箱
python main.py --new-only --send
```

### 4. 配置每日自动运行

```bash
# 安装 cron 任务（每天 08:00 自动运行）
crontab cron.conf

# 查看日志
tail -f data/cron.log
```

### 5. 配置 Kindle 推送（可选）

在 `cron_update.sh` 中取消注释并填入：

```bash
export KINDLE_EMAIL="yourname@kindle.com"
export SENDER_EMAIL="your@gmail.com"
export SENDER_PASSWORD="your-app-password"
```

---

## 公网 RSS 地址

文件通过 GitHub Pages 自动托管，可直接填入任何 RSS 阅读器：

```
https://rickymao-apple.github.io/jpm-rss-feed/jpm_research.xml](https://rickymao-apple.github.io/jpm-rss-kindle/data/jpm_research.xml
```

---

## 项目结构

```
jpm-rss-kindle/
├── main.py             # 主流程入口
├── scraper.js          # Playwright 列表页爬虫
├── crawler.py          # HTTP 爬虫 & 数据解析
├── detail_scraper.py   # 批量详情页爬虫
├── translate.py        # 翻译模块（MyMemory / 腾讯云）
├── rss_gen.py          # RSS 2.0 生成器
├── kindle.py           # Kindle 邮件推送
├── cron_update.sh      # cron 自动化脚本
├── cron.conf           # crontab 配置
└── data/
    ├── articles.json       # 文章缓存（增量状态）
    ├── jpm_research.xml    # 生成的 RSS 文件
    └── cron.log            # 运行日志
```

---

## 翻译质量

| 引擎 | 免费额度 | 质量 | 配置难度 |
|------|---------|------|---------|
| MyMemory | 1,000 字/天（匿名） | ⭐⭐⭐ | 无需配置 |
| 腾讯云翻译 | 500 万字/月 | ⭐⭐⭐⭐⭐ | 需注册腾讯云 |

---

## License

MIT — 随意 fork，有用的话点个 ⭐
