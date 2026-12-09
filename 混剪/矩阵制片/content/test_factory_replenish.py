import unittest
from matching import excluded_factory_media, excluded_factory_shot

class ReplenishReviewTests(unittest.TestCase):
 def test_packaging_reaches_scene_level_verification(self):
  self.assertFalse(excluded_factory_media('粉剂条包包装机.mp4'))
  self.assertFalse(excluded_factory_media('混料.mp4',source_title='保健食品工厂提供研发生产包装一站式服务'))
  self.assertFalse(excluded_factory_shot('7101164383224499497',200,202.72))
  self.assertTrue(excluded_factory_shot('7101164383224499497',202.72,203.70))
  self.assertFalse(excluded_factory_shot('7101164383224499497',203.70,206.30))

if __name__=='__main__':unittest.main()
