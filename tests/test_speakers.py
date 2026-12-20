import unittest
from speakers import SpeakerTracker, _BANDS
from unittest.mock import patch
from types import SimpleNamespace
class Tests(unittest.TestCase):
 def test_consent_and_erasure(self):
  t=SpeakerTracker()
  a=(1.,)*len(_BANDS)
  with self.assertRaises(ValueError): t.enroll_embedding('Ana',1,[a,a])
  p=t.enroll_embedding('Ana',True,[a,a])
  with patch('speakers.embedding',return_value=a):
   s=t.classify(b'')
  self.assertEqual(t.label(s),'Maybe Ana')
  t.delete(p)
  self.assertEqual(t.label(s),'Speaker 1')
  t.rename(s,'Ana')
  self.assertEqual(t.label(s),'Ana')
  t.clear()
  self.assertEqual(t.label(s),'Unknown')
 def test_silence_unknown(self):
  self.assertIsNone(SpeakerTracker().classify(bytes(64000)))
 def test_reuse_and_hold(self):
  t=SpeakerTracker()
  a=(1.,)*len(_BANDS)
  b=(3.,)*len(_BANDS)
  mid=(2.,)*len(_BANDS)
  with patch('speakers.embedding',side_effect=[a,b,a,mid]):
   self.assertEqual([t.classify(b'') for i in range(4)],['s1','s2','s1',None])
if __name__ == '__main__':
 unittest.main()
