# JPM 研究选读

从 [J.P. Morgan 公开研究页](https://www.jpmorgan.com/insights/research) 整理文章，支持本地全文、中文翻译、RSS 和 Kindle 邮件。独立项目，与摩根大通无隶属关系。

**[订阅公开索引](https://raw.githubusercontent.com/rickymao-apple/jpm-rss-kindle/main/data/jpm_research.xml)** · [检查更新记录](https://github.com/rickymao-apple/jpm-rss-kindle/actions/workflows/research.yml)

公开 RSS 仅包含标题、分类、日期和原文链接。旧版 GitHub Pages 链接请更换为上面的地址。自动任务每天约北京时间 08:12 尝试更新，最多保留 60 条。首页和翻页均使用公开页面，按规范化后的链接去重。翻译服务暂不可用时标题会保留英文，下次重试。列表为空或加载失败时保留旧文件。完整文章和邮件配置留在本机。

## 本地运行

推荐 Python 3.12。列表和详情使用同一套 Python Playwright，无需另装 Node。升级 Playwright 后重新运行浏览器安装命令。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium
python main.py --list-only --max 3 --no-translate --output data/private-preview.xml
python main.py --new-only --max 10
```

Windows 用 `.venv\Scripts\activate` 激活。Linux 首次安装可使用 `python -m playwright install --with-deps chromium`。

本地 RSS 位于 `data/private.xml`。缓存和待投递队列分别位于 `data/articles.json` 和 `data/state.json`。这些文件已列入 Git 忽略规则。若另设输出路径，注意不要将全文或个人信息提交到公共仓库。

| 选项 | 用途 |
| --- | --- |
| `--new-only` | 默认增量更新，重试上次遗漏的详情和翻译 |
| `--full` | 重新抓取当前列表，搭配发送选项会重发本批文章 |
| `--list-only` | 预览列表，不改增量状态 |
| `--max 10` | 最多读取 10 条列表记录，每轮最多抓取 10 篇详情 |
| `--no-translate` | 保留原文，不向翻译服务提交文本 |
| `--re-translate` | 重新翻译已缓存的文章 |
| `--send` | 投递本次新增和此前待重试的文章，无更新不重复发送 |

默认会把需翻译的文字提交给 MyMemory。设置环境变量 `TENCENT_SECRET_ID` 和 `TENCENT_SECRET_KEY` 后优先使用腾讯云，失败时回退至 MyMemory。请只处理有权使用的内容。服务配额、访问限制和网页变动都可能影响结果。未完成时进程返回非零状态，已处理的段落会留在本机缓存。

## Kindle

在 Amazon 的个人文档设置中授权发件地址。通过环境变量设置 `KINDLE_EMAIL`、`SENDER_EMAIL` 和 `SENDER_PASSWORD`，使用邮件服务商提供的应用密码。默认走 smtp.gmail.com 的 587 端口和 STARTTLS，可设置 `SMTP_SERVER` 与 `SMTP_PORT`。

```sh
python main.py --new-only --send
```

程序会附上 UTF-8 HTML 文件。邮件服务器接收成功后才会移除对应的待发送记录。是否已到达设备仍需在 Kindle 端确认。若已有缓存且想补发，请明确使用 `--full --max 3 --send`。

## 定时运行

Mac 或 Linux 可在项目目录运行以下命令打印当前机器的计划行，再通过 `crontab -e` 添加一次，保留原有任务。按机器本地时间执行。

```sh
printf '0 8 * * * cd "%s" && ./cron_update.sh >> data/cron.log 2>&1\n' "$PWD"
```

`cron_update.sh` 只做本地更新，不需要 GitHub 令牌。它会读取本机自建的 shell 格式 `.env`，仅加载自己维护的文件。使用 `SEND_KINDLE=1` 开启投递，`TRANSLATE=0` 关闭翻译。命令行运行 `main.py` 时请直接使用环境变量。

## 验证与发布

```sh
python -m unittest discover -s tests -v
python public_feed.py
```

第二条命令只更新公开索引。GitHub Actions 先运行离线测试，再安装匹配的 Chromium 并读取官网，只提交 `data/jpm_research.xml`。无需个人 GitHub 令牌、Kindle 地址或本地缓存。上游不可用或 git 推送失败时，工作流会将该次运行标为失败。
