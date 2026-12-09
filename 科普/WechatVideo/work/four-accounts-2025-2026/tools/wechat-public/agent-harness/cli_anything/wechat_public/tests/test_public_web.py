import unittest
from unittest.mock import patch
from urllib.error import URLError
from cli_anything.wechat_public.core.public_web import parse_article,fetch_article,PublicWebError
class Tests(unittest.TestCase):
 def test_article(self):
  h='<meta property="og:title" content="标题"><div id="js_name">账号</div><div id="js_content" style="display:none"><p>正文一</p><p>正文二</p></div><script>var ct = "1735689600";</script>'
  r=parse_article(h,'https://mp.weixin.qq.com/s?__biz=AAA&mid=1&idx=1&sn=xyz')
  self.assertEqual((r['title'],r['author'],r['text'],r['published_at'],r['source_id']['mid']),('标题','账号','正文一\n正文二','2025-01-01T00:00:00+00:00','1'))
 def test_short_canonical_and_visible_ct(self):
  h='<link rel="canonical" href="https://mp.weixin.qq.com/s?__biz=AAA&amp;mid=2&amp;idx=1&amp;sn=xxx&amp;scene=4"><div id="activity-name">真实题名</div><div id="js_name">真实账号</div><div id="js_profile_qrcode_name">真实账号</div><div id="js_content">ct=1735689600 只是正文。</div>'
  r=parse_article(h,'https://mp.weixin.qq.com/s/short-token?scene=1')
  self.assertEqual(r['author'],'真实账号');self.assertEqual(r['published_at'],'');self.assertEqual(r['source_id']['mid'],'2');self.assertNotIn('scene=',r['url'])
 def test_og_preview_canonical(self):
  h='<meta name="og:url" content="https://mp.weixin.qq.com/s?__biz=AAA&amp;mid=3&amp;idx=1&amp;sn=bbb&amp;scene=1"><meta property="og:title" content="标题"><div id="js_content">正文</div><script>var ct=1735689600;</script>'
  r=parse_article(h,'https://mp.weixin.qq.com/s/short')
  self.assertEqual(r['source_id']['mid'],'3');self.assertEqual(r['published_at'],'2025-01-01T00:00:00+00:00');self.assertNotIn('scene=',r['url'])
 def test_errors(self):
  for h,code in [('<p>环境异常，请完成验证</p>','challenge'),('<div id="activity-name">标题</div><div id="js_content">付费阅读全文</div>','paid'),('<title>无正文</title>','parse')]:
   with self.assertRaises(PublicWebError) as c:parse_article(h)
   self.assertEqual(c.exception.code,code)
  with self.assertRaises(PublicWebError) as c:fetch_article('https://mp.weixin.qq.com.evil.example/s')
  self.assertEqual(c.exception.code,'invalid_url')
  with patch('urllib.request.OpenerDirector.open',side_effect=URLError('offline')):
   with self.assertRaises(PublicWebError) as c:fetch_article('https://mp.weixin.qq.com/s')
   self.assertEqual(c.exception.code,'network')
if __name__=='__main__':unittest.main()
