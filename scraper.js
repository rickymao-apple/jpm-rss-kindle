/**
 * JPM Research Page Scraper
 * 使用 Playwright 渲染 JS 页面，提取研报列表
 * 输出 JSON 到 stdout
 */
const { chromium } = require('playwright');

const LIST_URL = 'https://www.jpmorgan.com/insights/research/reports';

(async () => {
    const browser = await chromium.launch({
        headless: true,
        args: ['--no-sandbox', '--disable-setuid-sandbox']
    });

    try {
        const context = await browser.newContext({
            userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
            viewport: { width: 1440, height: 900 },
        });

        const page = await context.newPage();
        console.error('Navigating to JPM research page...');
        await page.goto(LIST_URL, { waitUntil: 'domcontentloaded', timeout: 60000 });

        // 等待卡片加载
        console.error('Waiting for cards to load...');
        await page.waitForSelector('.card-title', { timeout: 15000 }).catch(() => {});
        await page.waitForTimeout(2000);

        // 滚动加载更多
        console.error('Scrolling to load more articles...');
        let prevCount = 0;
        for (let round = 0; round < 8; round++) {
            await page.evaluate(() => window.scrollBy(0, 2000));
            await page.waitForTimeout(1500);
            const count = await page.$$eval('.card-title', els => els.length);
            console.error(`  Round ${round + 1}: ${count} cards`);
            if (count === prevCount) break;
            prevCount = count;
        }

        // 提取文章数据
        const articles = await page.evaluate(() => {
            const results = [];
            const seen = new Set();

            // 每个卡片结构：a > div.card > div.card-body > div.card-title
            const cards = document.querySelectorAll('.card-title');
            
            for (const titleEl of cards) {
                // 找到包含标题的链接
                const link = titleEl.closest('a[href]');
                if (!link) continue;
                
                const href = link.href;
                if (!href || seen.has(href)) continue;
                
                // 跳过非 global-research 链接
                if (!href.includes('/insights/global-research/') && !href.includes('/insights/research/')) continue;
                if (href.match(/\/insights\/(research|global-research)$/)) continue;
                
                seen.add(href);

                const title = titleEl.textContent.trim();
                if (!title || title.length < 5) continue;

                // 找到 card-body 获取更多信息
                const cardBody = titleEl.closest('.card-body') || link.closest('.card') || link.parentElement;
                
                let summary = '';
                let date = '';
                let category = '';

                if (cardBody) {
                    // 获取所有文本节点和段落
                    const allText = [];
                    const children = cardBody.querySelectorAll('p, .card-text, [class*="summary"], [class*="description"], [class*="date"], [class*="excerpt"], [class*="meta"], time, span');
                    
                    for (const child of children) {
                        const text = child.textContent.trim();
                        if (!text) continue;
                        
                        const tag = child.tagName.toLowerCase();
                        const cls = (child.className || '').toLowerCase();
                        
                        // 检查是否是日期
                        if (tag === 'time' || cls.includes('date') || cls.includes('publish') || cls.includes('meta')) {
                            if (!date) date = child.getAttribute('datetime') || text;
                            continue;
                        }
                        
                        // 跳过标题
                        if (child === titleEl || child.contains(titleEl)) continue;
                        
                        // 收集为摘要
                        allText.push(text);
                    }
                    
                    summary = allText.join(' ').replace(/\s+Learn more\s*/gi, '').trim();
                    
                    // 如果没找到日期，尝试从文本中提取
                    if (!date) {
                        const dateMatch = summary.match(/((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4})/i);
                        if (dateMatch) {
                            date = dateMatch[1];
                            summary = summary.replace(dateMatch[0], '').trim();
                        }
                    }
                }

                // 提取分类
                const urlParts = href.replace(/\/$/, '').split('/');
                category = urlParts.length >= 2 ? urlParts[urlParts.length - 2] : 'research';

                results.push({
                    title,
                    url: href,
                    category,
                    summary: summary.substring(0, 500),
                    date: date || '',
                });
            }

            return results;
        });

        console.error(`Found ${articles.length} articles`);
        console.log(JSON.stringify(articles, null, 2));

    } catch (err) {
        console.error('Error:', err.message);
        process.exit(1);
    } finally {
        await browser.close();
    }
})();
