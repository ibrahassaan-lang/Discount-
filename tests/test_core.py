import datetime as dt, unittest
from collector import safe_url, eligible, deals
class Core(unittest.TestCase):
 def test_url(self):
  self.assertFalse(safe_url('https://amazon.sa.evil.test/dp/x','amazon.sa'))
  self.assertFalse(safe_url('javascript:alert(1)','amazon.sa'))
  self.assertFalse(safe_url('https://www.noon.com/uae-en/a/p/','noon.com'))
  self.assertTrue(safe_url('https://www.amazon.sa/dp/test','amazon.sa'))
 def test_history(self):
  clock=dt.datetime.now(dt.timezone.utc)
  current=dict(identity='test',store='amazon-sa',seller='seller',variant='128gb',condition='new',purchaseConditions='public',available=True,currency='SAR',price=60,sourceType='direct-evidence',evidence='test-fixture',observedAt=clock.isoformat())
  old=dict(current,price=100,observedAt=(clock-dt.timedelta(days=2)).isoformat())
  self.assertEqual(deals([old,current],clock)[0]['discount'],40)
  self.assertEqual(deals([dict(old,variant='256gb'),current],clock),[])
  self.assertFalse(eligible(dict(current,sourceType='search-index'),clock))
  self.assertEqual(deals([dict(old,sourceType='store-list-price'),current],clock),[])
  self.assertEqual(deals([old,dict(current,observedAt=(clock-dt.timedelta(hours=13)).isoformat())],clock),[])
if __name__=='__main__':unittest.main()
