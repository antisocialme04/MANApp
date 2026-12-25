import unittest
from test_hub import HubTest
from app import app, one

class AuthFlowTest(HubTest):
    def test_invitation_approval_and_login(self):
        admin,u=self.create("Invite test church")
        code=one("SELECT code FROM churches WHERE id=:id",id=u["church"])["code"]
        member=app.test_client()
        self.assertEqual(member.get("/join/"+code,follow_redirects=True).status_code,200)
        self.assertIn(code.encode(),member.get("/join/"+code,follow_redirects=True).data)
        decorated="  "+code[:5].lower()+"-"+code[5:].lower()+" "
        res=self.post(member,"/account",action="join",name="Member",email="join@example.com",password="Member-password-123",code=decorated,role="member")
        self.assertEqual(res.status_code,302)
        self.assertIn(b"Account pending",member.get("/").data)
        m=one("SELECT * FROM users WHERE church=:c AND email=:e",c=u["church"],e="join@example.com")
        self.assertIsNotNone(m)
        self.assertEqual(self.post(admin,"/member",id=m["id"],role="member",status="approved",dept="").status_code,302)
        self.assertIn(b"Welcome, Member",member.get("/").data)
        self.post(member,"/logout")
        member.get("/")
        self.post(member,"/account",action="login",email="join@example.com",password="Member-password-123",code="")
        self.assertIn(b"Welcome, Member",member.get("/").data)
        self.post(member,"/logout")
        member.get("/")
        self.post(member,"/account",action="login",email="join@example.com",password="Member-password-123",code=decorated)
        self.assertIn(b"Welcome, Member",member.get("/").data)
        self.assertEqual(member.get("/hub").status_code,200)
    def test_invalid_invite(self):
        c=app.test_client(); c.get("/")
        self.post(c,"/account",action="join",name="Wrong",email="wrong@example.com",password="Password123",code="NOT-A-CODE",role="member")
        self.assertIn(b"Invitation code not found",c.get("/").data)
        self.assertIsNone(one("SELECT * FROM users WHERE email=:e",e="wrong@example.com"))
