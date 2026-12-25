from test_hub import HubTest
from app import app,one,q

class NotificationTest(HubTest):
    def test_notification_permissions_and_read_state(self):
        admin,a=self.create("Notification church")
        other,b=self.create("Unrelated church")
        member=app.test_client();member.get("/")
        code=one("SELECT code FROM churches WHERE id=:c",c=a["church"])["code"]
        self.post(member,"/account",action="join",name="Member",email="notification-member@example.com",password="Test-password-123",code=code,role="member")
        m=one("SELECT * FROM users WHERE church=:c AND email=:e",c=a["church"],e="notification-member@example.com")
        feed=lambda c:c.get("/api/notifications").get_json()
        self.assertEqual(member.get("/api/notifications").status_code,403)
        self.assertEqual(self.client.get("/api/notifications").status_code,403)
        self.assertIn("member:"+m["id"],[i["id"] for i in feed(admin)["items"]])
        self.assertNotIn("member:"+m["id"],[i["id"] for i in feed(other)["items"]])
        self.post(admin,"/member",id=m["id"],role="member",status="approved",dept="Media")
        self.assertNotIn("member:"+m["id"],[i["id"] for i in feed(admin)["items"]])
        self.post(admin,"/hub/action",action="publish",kind="sermon",title="Sunday sermon")
        self.assertTrue(any(i["kind"]=="announcement" for i in feed(member)["items"]))
        self.assertFalse(any(i["kind"]=="announcement" for i in feed(other)["items"]))
        self.post(member,"/hub/action",action="help",body="Confidential care")
        self.assertTrue(any(i["kind"]=="message" for i in feed(admin)["items"]))
        self.assertNotIn(b"Confidential care",admin.get("/api/notifications").data)
        h=one("SELECT id FROM hub_help WHERE member=:m",m=m["id"])
        self.post(admin,"/hub/action",action="reply",id=h["id"],reply="Private reply")
        self.assertTrue(any(i["kind"]=="message" for i in feed(member)["items"]))
        self.post(member,"/services/action",action="read")
        self.assertEqual(feed(member)["unread"],0)
        self.assertIn(b"ma-sound",member.get("/").data)
        self.assertIn(b"AudioContext",member.get("/ui/manapp.js").data)
