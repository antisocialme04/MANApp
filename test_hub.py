import os, tempfile, unittest, re
folder=tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"]="sqlite:///"+folder.name+"/test.sqlite3"
os.environ["SECRET_KEY"]="local-test-only"
from app import app, q, one

class HubTest(unittest.TestCase):
    def setUp(self):
        self.client=app.test_client()
        self.client.get("/")
    def post(self, client, path, **data):
        with client.session_transaction() as s: data["csrf"]=s["csrf"]
        return client.post(path,data=data)
    def create(self, name):
        c=app.test_client(); c.get("/")
        self.assertEqual(self.post(c,"/account",action="create",name="Admin",church=name,email="test@example.com",password="Test-password-123").status_code,302)
        with c.session_transaction() as s: mid=s["uid"]
        u=one("SELECT * FROM users WHERE id=:id",id=mid)
        return c,u
    def test_hub_workflow(self):
        a,u=self.create("Test church")
        b,v=self.create("Other church")
        self.assertEqual(a.get("/hub").status_code,200)
        self.assertEqual(a.get("/hub/id/"+u["id"]).status_code,200)
        self.assertEqual(a.get("/hub/qr/"+u["id"]).mimetype,"image/png")
        self.assertEqual(b.get("/hub/qr/"+u["id"]).status_code,404)
        self.assertEqual(self.client.get("/hub").status_code,403)
        for _ in range(2):
            self.assertEqual(self.post(a,"/hub/action",action="checkin",member="MANApp:"+u["id"],service="Sunday",day="2026-12-25").status_code,302)
        self.assertEqual(len(q("SELECT * FROM checkins WHERE church=:c",c=u["church"])),1)
        self.assertEqual(self.post(a,"/hub/action",action="details",family="Example",baptism="2020-01-01",birthday="",anniversary="").status_code,302)
        self.assertEqual(self.post(a,"/hub/action",action="site",headline="Welcome",about="Public",published="yes").status_code,302)
        self.assertEqual(self.post(a,"/hub/action",action="publish",kind="sermon",title="Hope",link="https://example.com").status_code,302)
        self.assertEqual(a.get("/church/"+u["church"]).status_code,200)
        self.assertIn(b"Hope",a.get("/church/"+u["church"]).data)
        self.assertEqual(a.get("/hub/export/members").status_code,200)
        self.assertEqual(a.get("/hub/export/giving").status_code,200)
        self.assertEqual(self.post(a,"/hub/action",action="help",body="Private care").status_code,302)
        self.assertNotIn(b"Private care",b.get("/hub").data)
        self.assertNotIn(b"Private care",a.get("/church/"+u["church"]).data)
        self.assertEqual(a.post("/hub/action",data={"action":"site"}).status_code,400)
    def test_health(self):
        self.assertEqual(self.client.get("/health").status_code,200)
        self.assertEqual(self.client.get("/manifest.webmanifest").status_code,200)

if __name__=="__main__": unittest.main()
