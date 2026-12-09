"""Offline regression for creator work manager response matching."""
import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'sidecar'))
from publish_receipt import match_douyin_packet

class ManagerReceiptTests(unittest.TestCase):
 def test_caption_prefix_and_exact_top_string_identifier(self):
  packet={'total':1,'aweme_list':[{'aweme_id':'7715358927281524011','caption':'这款维生素为何下架？ 口岸关注的是配方。 #接骨木','statistics':{'aweme_id':7715358927281524000},'create_time':1735689600,'status_value':1}]}
  hit=match_douyin_packet(packet,'这款维生素为何下架？','口岸关注的是配方。',1735689599.9)
  self.assertEqual(hit['status'],'found');self.assertEqual(hit['work_id'],'7715358927281524011')
  self.assertEqual(hit['post_url'],'https://www.douyin.com/video/7715358927281524011');self.assertEqual(hit['created_at'],1735689600)
 def test_exact_or_whitespace_prefix_not_partial_title(self):
  def match(title):return match_douyin_packet({'aweme_list':[{'aweme_id':'7715358927281524011','item_title':title,'create_time':100}]},'测试标题',posted_after=99)
  self.assertEqual(match('测试标题延伸')['status'],'empty');self.assertEqual(match('测试标题\n正文')['status'],'found')
 def test_numeric_or_nested_ids_never_used(self):
  packet={'aweme_list':[{'aweme_id':7715358927281524000,'caption':'测试标题','create_time':100,'extra':{'aweme_id':'7715358927281524011'}}]}
  self.assertEqual(match_douyin_packet(packet,'测试标题',posted_after=99)['status'],'unknown')
 def test_duplicate_title_requires_time_description_and_uniqueness(self):
  packet={'aweme_list':[{'aweme_id':'7715358927281524011','caption':'测试标题 旧描述','create_time':50}, {'aweme_id':'7715358927281524012','caption':'测试标题 新描述','create_time':105}]}
  self.assertEqual(match_douyin_packet(packet,'测试标题')['status'],'unknown')
  self.assertEqual(match_douyin_packet(packet,'测试标题','新描述',100)['work_id'],'7715358927281524012')
  self.assertEqual(match_douyin_packet(packet,'测试标题',None,100)['work_id'],'7715358927281524012')
  self.assertEqual(match_douyin_packet(packet,'测试标题',None,1)['status'],'ambiguous')
 def test_work_id_precedes_search_fields_and_preserves_last_digits(self):
  packet={'total':99,'has_more':True,'aweme_list':[{'aweme_id':'7715358927281524011','caption':'与原文不同','create_time':5}]}
  self.assertEqual(match_douyin_packet(packet,'原始标题',work_id='7715358927281524011')['work_id'],'7715358927281524011')
  self.assertEqual(match_douyin_packet(packet,'原始标题',work_id='7715358927281524000')['status'],'empty')
 def test_delayed_search_and_missing_time_do_not_false_confirm(self):
  self.assertEqual(match_douyin_packet({'aweme_list':[]},'测试标题',posted_after=100)['status'],'empty')
  self.assertEqual(match_douyin_packet({'aweme_list':[{'aweme_id':'7715358927281524011','caption':'测试标题'}]},'测试标题',posted_after=100)['status'],'empty')
 def test_incomplete_results_never_confirmed_by_fallback(self):
  packet={'has_more':True,'aweme_list':[{'aweme_id':'7715358927281524011','caption':'测试标题','create_time':101}]}
  self.assertEqual(match_douyin_packet(packet,'测试标题',posted_after=100)['status'],'unknown')

class PublishResponseTests(unittest.IsolatedAsyncioTestCase):
 async def test_only_exact_string_id_from_successful_publish_post(self):
  import json
  import publish_events as events
  class Request: method='POST'
  class Response:
   def __init__(self,url,payload):self.url=url;self.payload=payload;self.status=200;self.request=Request()
   async def text(self):return json.dumps(self.payload)
  events.attempted=True;events.expected_work=('douyin','标题');events.submit_work_ids.clear()
  await events.capture_submit_response(Response('https://creator.douyin.com/aweme/v1/publish/',{'status_code':0,'aweme_id':'7715358927281524011'}))
  await events.capture_submit_response(Response('https://creator.douyin.com/aweme/v1/publish/',{'status_code':0,'aweme_id':7715358927281524000}))
  await events.capture_submit_response(Response('https://creator.douyin.com/janus/douyin/creator/pc/work_list',{'status_code':0,'aweme_id':'7715358927281524012'}))
  self.assertEqual(events.submit_work_ids,{'7715358927281524011'})
if __name__=='__main__':unittest.main()
