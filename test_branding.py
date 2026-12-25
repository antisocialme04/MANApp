from test_hub import HubTest
from app import app

class BrandingTest(HubTest):
    def test_shared_navigation(self):
        c,u=self.create("Branded church")
        for path in ("/","/hub","/services","/hub/member/"+u["id"]):
            res=c.get(path)
            self.assertEqual(res.status_code,200)
            self.assertIn(b'ma-sidebar',res.data)
            self.assertIn(b'/services#alerts',res.data)
            self.assertIn(b'/hub#directory',res.data)
            self.assertIn(b'/ui/manapp.css',res.data)
        self.assertEqual(c.get("/ui/manapp.css").status_code,200)
        self.assertIn(b'#c91624',c.get("/ui/manapp.css").data)
        self.assertEqual(c.get("/ui/manapp.js").status_code,200)
        r=self.post(c,"/hub/action",action="help",body="Example",_screen="care")
        self.assertEqual(r.headers["Location"],"/hub#care")
