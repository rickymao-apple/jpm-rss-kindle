/**
 * JPM DOM structure inspector
 * 用于调试页面结构
 */
const { chromium } = require('playwright');
const LIST_URL = 'https://www.jpmorgan.com/insights/research/reports';

(async () => {
    const browser = await chromium.launch({ headless: true });
    const context = await browser.newContext({
        userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36',
        viewport: { width: 1440, height: 900 },
    });
    const page = await context.newPage();
    await page.goto(LIST_URL, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.waitForTimeout(5000);

    // 获取前3个 global-research 链接周围的 DOM 结构
    const info = await page.evaluate(() => {
        const links = document.querySelectorAll('a[href*="/insights/global-research/"]');
        const results = [];
        for (let i = 0; i < Math.min(3, links.length); i++) {
            const link = links[i];
            // Walk up 4 levels and get outerHTML
            let el = link;
            let parentChain = '';
            for (let j = 0; j < 5 && el; j++) {
                parentChain += `\n--- Level ${j}: <${el.tagName} class="${el.className || ''}">`;
                if (el.className) parentChain += ` (class: "${el.className.substring(0, 100)}")`;
                el = el.parentElement;
            }
            results.push({
                href: link.href,
                text: link.textContent.trim().substring(0, 100),
                parentChain,
                outerHTML: link.outerHTML.substring(0, 500),
            });
        }
        
        // Also check if there's a specific card/teaser structure
        const cards = document.querySelectorAll('[class*="card"], [class*="insight"], [class*="teaser"], [class*="research-item"]');
        const cardInfo = [];
        for (let i = 0; i < Math.min(3, cards.length); i++) {
            cardInfo.push({
                tag: cards[i].tagName,
                class: cards[i].className.substring(0, 150),
                childCount: cards[i].children.length,
                innerSnippet: cards[i].innerHTML.substring(0, 300),
            });
        }
        
        return { links: results, cards: cardInfo };
    });
    
    console.log(JSON.stringify(info, null, 2));
    await browser.close();
})();
