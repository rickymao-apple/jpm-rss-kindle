import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, MagicMock
from xml.etree import ElementTree as ET

import crawler
import kindle
import main
import public_feed
import translate
from rss_gen import generate_rss

URL = 'https://www.jpmorgan.com/insights/global-research/economy/macro'
ROW = dict(title='Macro insights', url=URL, date='2026-12-02', summary='News')
FULL = dict(ROW, content_html='<p>完整正文。</p>')
CARD = f'''<li class="article-card"><div class="dynamic-grid__title-date">
<a href="{URL}?tracking=on">Macro insights</a><p class="dynamic-grid__date">December 02, 2026</p>
</div><p class="dynamic-grid__desc">News</p><a href="{URL}">Read more</a></li>'''


class ResearchTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.output = self.root / 'feed.xml'
        self._enter(patch.dict(os.environ, {}, clear=True))
        self._enter(patch.multiple(main, DATA_DIR=self.root, STATE_FILE=self.root/'state.json',
                                   ARTICLES_FILE=self.root/'articles.json', RSS_OUTPUT=self.output))
        self._enter(patch('translate.time.sleep'))
        self._enter(patch.object(translate, 'TENCENT_SECRET_ID', ''))

    def _enter(self, p):
        self.addCleanup(p.stop)
        return p.start()

    def test_current_listing(self):
        self.assertEqual(crawler.parse_listing(CARD + CARD), [dict(ROW, category='economy')])
        self.assertFalse(crawler.parse_listing(CARD.replace('www.jpmorgan.com', 'other.example')))

    def test_click_load_more(self):
        page = MagicMock()
        page.url = crawler.LIST_URL
        page.content.side_effect = [CARD, CARD + CARD.replace('macro', 'latest').replace('02,', '07,')]
        rows = crawler.collect_listing(page, 2)
        self.assertEqual(rows[0]['date'], '2026-12-07')
        page.get_by_role.return_value.first.click.assert_called_once()

    def test_empty_listing_fails(self):
        page = MagicMock()
        page.url = crawler.LIST_URL
        page.content.return_value = '<html>unrelated</html>'
        with self.assertRaises(crawler.ScrapeError):
            crawler.collect_listing(page, 5)

    def test_article_not_truncated_to_teaser(self):
        html = '<div id="main"><aside><article><p>Teaser</p></article></aside><div class="cmp-text"><p>' + (
            'Actual text. ' * 30) + '</p></div><footer><p>Footer</p></footer></div>'
        _, body = crawler.parse_detail(html)
        self.assertIn('Actual text', body)
        self.assertNotIn('Footer', body)
        self.assertNotIn('Teaser', body)

    def test_byte_chunks(self):
        for s in ('a'*451, 'a'*1801, '€'*600 + 'hello'):
            pieces = list(translate.chunks(s))
            self.assertEqual(''.join(pieces), s)
            self.assertTrue(all(0 < len(x.encode()) <= 450 for x in pieces))
            with patch.object(translate, '_translate_mymemory', side_effect=lambda v:v):
                self.assertEqual(translate._translate_text(s), s)

    def test_failed_translation_retried_and_legacy_cache_repaired(self):
        row = dict(ROW, _translated=True)
        with patch.object(translate, '_translate_mymemory', side_effect=['宏观', None, '摘要']) as api:
            translate.translate_article(row)
            self.assertFalse(row['_translated'])
            translate.translate_article(row)
            self.assertTrue(row['_translated'])
            self.assertEqual(row['summary_zh'], '摘要')
            self.assertEqual(api.call_count, 3)

    def test_body_retry_resumes_after_completed_paragraph(self):
        row = dict(content_html='<p>one</p><p>two</p>')
        with patch.object(translate, '_translate_mymemory', side_effect=['一', None, '二']) as api:
            translate.translate_article(row)
            translate.translate_article(row)
            self.assertEqual(row['content_html_zh'], '<p>一</p><p>二</p>')
            self.assertEqual(api.call_count, 3)

    def test_rss_order_and_html_attachment(self):
        generate_rss([dict(ROW,date='2026-01-01',url=URL+'2'), FULL], self.output)
        xml = self.output.read_text(encoding='utf8')
        self.assertEqual(ET.fromstring(xml).findtext('channel/item/link'), URL)
        with patch('kindle.smtplib.SMTP') as smtp:
            server = smtp.return_value.__enter__.return_value
            server.send_message.return_value = {}
            self.assertTrue(kindle.send_to_kindle_via_email(xml, 'to@example.org', 'from@example.org', 'fake'))
            msg = server.send_message.call_args.args[0]
            attachment, = msg.iter_attachments()
            self.assertTrue(attachment.get_filename().endswith('.html'))
            self.assertEqual(attachment.get_content_type(), 'text/html')
            self.assertIn('完整正文。', attachment.get_payload(decode=True).decode('utf8'))

    def test_empty_does_not_clobber_feed(self):
        self.output.write_bytes(b'old')
        with self.assertRaises(ValueError):
            generate_rss([], self.output)
        self.assertEqual(self.output.read_bytes(), b'old')

    def test_incremental_detail_and_send_retries(self):
        with patch.object(main, 'crawl_report_list',return_value=[ROW]), patch.object(
                main, 'crawl_details_batch', side_effect=[[ROW], [FULL]]) as details, patch.object(
                main, 'deliver', side_effect=[False, True]) as send:
            codes = [main.main(['--new-only','--no-translate','--send']) for _ in range(4)]
            self.assertEqual(codes, [1,1,0,0])
            self.assertEqual(details.call_count, 2)
            self.assertEqual(send.call_count, 2)
            self.assertEqual(send.call_args.args[0][0]['url'], URL)

    def test_no_backfill_or_duplicate_when_nothing_new(self):
        with patch.object(main,'crawl_report_list',return_value=[ROW]), patch.object(
                main,'crawl_details_batch',return_value=[FULL]), patch.object(main,'deliver') as send:
            self.assertEqual(main.main(['--no-translate']), 0)
            self.assertEqual(main.main(['--new-only','--send','--no-translate']), 0)
            send.assert_not_called()

    def test_publication_does_not_publish_private_data(self):
        with patch.object(public_feed, '_translate_text',return_value='公开标题'):
            public_feed.update_public([FULL], self.output)
            before = self.output.read_bytes()
            self.assertNotIn('完整正文'.encode(), before)
            with self.assertRaises(ValueError):
                public_feed.update_public([], self.output)
            public_feed.update_public([ROW], self.output)
            self.assertEqual(self.output.read_bytes(), before)

    def test_failed_source_does_not_replace_feed(self):
        self.output.write_bytes(b'old')
        with patch.object(main,'crawl_report_list',return_value=[]):
            self.assertEqual(main.main(['--list-only','--no-translate']),1)
            self.assertEqual(self.output.read_bytes(), b'old')
