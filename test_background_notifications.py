from test_hub import HubTest
from app import app,one
from unittest.mock import patch
import os,json

class BackgroundNotificationTest(HubTest):
    def test_background_subscription_baseline_and_event(self):
        admin,a=self.create("Background notification church")
        member=app.test_client();member.get("/")
        code=one("SELECT code FROM churches WHERE id=:c",c=a["church"])["code"]
        self.post(member,"/account",action="join",name="Push member",email="push-member@example.com",password="Test-password-123",code=code,role="member")
        m=one("SELECT * FROM users WHERE church=:c AND email=:e",c=a["church"],e="push-member@example.com")
        self.post(admin,"/member",id=m["id"],role="member",status="approved",dept="")
        sub=json.dumps({"endpoint":"https://fcm.googleapis.com/fcm/send/test","keys":{"p256dh":"test","auth":"test"}})
        with patch.dict(os.environ,{"VAPID_PUBLIC_KEY":"test-public","VAPID_PRIVATE_KEY":"test-private","VAPID_SUBJECT":"https://example.com"}),patch("pywebpush.webpush") as push:
            self.post(member,"/services/action",action="push",subscription=sub)
            self.assertEqual(push.call_count,0)
            self.post(admin,"/record",kind="announcement",title="Church news",body="Sunday service")
            self.assertEqual(push.call_count,1)
            self.post(admin,"/record",kind="announcement",title="Another update",body="New event")
            self.assertEqual(push.call_count,2)
            self.post(member,"/logout")
            self.post(admin,"/record",kind="announcement",title="After logout",body="No push")
            self.assertEqual(push.call_count,2)
        self.assertEqual(member.get("/api/notifications").status_code,403)
