import unittest, os
from unittest.mock import patch
from test_hub import HubTest
from church_services import pay_hash, checked_pairs, verified_status, gateway_config, push_endpoint, video_id

class ServicesTest(HubTest):
    def test_services(self):
        a,u=self.create("Notifications test")
        b,v=self.create("Other notifications test")
        self.assertEqual(a.get("/services").status_code,200)
        self.assertIn(b"Daily scripture",a.get("/services").data)
        self.assertEqual(self.post(a,"/services/action",action="read").status_code,302)
        self.assertIn(b"Read",a.get("/services").data)
        self.assertEqual(self.post(a,"/services/action",action="room",title="Choir rehearsal",day="2026-12-25").status_code,302)
        self.assertIn(b"Choir rehearsal",a.get("/services").data)
        self.assertNotIn(b"Choir rehearsal",b.get("/services").data)
        self.assertEqual(self.post(a,"/gateway/paynow/start",category="Tithe",amount="10").status_code,302)
        self.assertIn(b"No money has been moved",a.get("/services").data)
        self.assertEqual(self.client.get("/services").status_code,403)
        self.assertEqual(self.client.post("/gateway/paynow/result/unknown").status_code,404)
    def test_signatures(self):
        pairs=[("Reference","MANAPP-123"),("Amount","10.00"),("PaynowReference","123"),("Status","Paid")]
        good=pairs+[("Hash",pay_hash(pairs,"test-key"))]
        d=checked_pairs(good,"test-key")
        self.assertEqual(verified_status(d,{"reference":"MANAPP-123","amount":1000}),"paid")
        with self.assertRaises(ValueError): checked_pairs(good,"wrong")
        with self.assertRaises(ValueError): verified_status(d,{"reference":"MANAPP-123","amount":999})
        with self.assertRaises(ValueError): checked_pairs(good+[("amount","1")],"test-key")
        self.assertFalse(push_endpoint("https://127.0.0.1/"))
        self.assertTrue(push_endpoint("https://fcm.googleapis.com/fcm/send/example"))
        self.assertEqual(video_id("https://youtu.be/abcdefghijk"),"abcdefghijk")
        self.assertFalse(video_id("https://evil.example/abcdefghijk"))
        with patch.dict(os.environ,{"DATABASE_URL":"sqlite:///test","MANAPP_PAYNOW_CHURCHES":'{"abc":{"id":"1","key":"x","currency":"USD"}}'}):
            self.assertIsNone(gateway_config("abc"))
