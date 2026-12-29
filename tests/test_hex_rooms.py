"""Only synthetic local targets. No account, CLI, user transcript, microphone or game."""
from unittest import TestCase
from unittest.mock import Mock, patch
import tempfile
import sys
from pathlib import Path
from contextlib import ExitStack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hex" / "coach_v3"))
import conversation_link as link

cli=link.gpt_cli
TARGET="00000000-1234-4000-8000-000000000022"
OTHER="00000000-1234-4000-8000-000000000023"
def yes():return True

def idle(target=TARGET,status="idle"):
    return dict(thread=dict(id=target,status=dict(type=status),ephemeral=False,modelProvider="openai"),
                modelProvider="openai",approvalPolicy="never",sandbox=dict(type="readOnly",networkAccess=False))

def data(new=False,room="match"):
    return dict(action="new-codex" if new else "check-codex",provider="codex-local",
                confirmed=True,room=room,target="" if new else TARGET)


class PublicTemplates(TestCase):
    def test_windows_checkout_retains_the_verified_templates(self):
        import role_cards
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder).resolve()
            for actor, (filename, _, _) in role_cards.FILES.items():
                verified = role_cards.card(actor, game=True)
                data = (role_cards.ROOT / filename).read_bytes().replace(b"\r\n", b"\n")
                path = dest / filename
                path.write_bytes(data.replace(b"\n", b"\r\n"))
                with patch.object(role_cards, "ROOT", dest):
                    self.assertEqual(verified, role_cards.card(actor, game=True))
                    path.write_bytes(data + b"modified")
                    with self.assertRaises(link.RelayError):
                        role_cards.card(actor, game=True)


class CodexRooms(TestCase):
    def enterContext(self, ctx):
        # Support Python 3.10 as well.
        stack = ExitStack()
        self.addCleanup(stack.close)
        return stack.enter_context(ctx)

    def setUp(self):
        self.made=[]
        self.methods=[]
        self.sandbox=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(link.os.environ,LOCALAPPDATA=self.sandbox))
        for key,value in (("locate","fake"),("chatgpt_login",True)):
            self.enterContext(patch.object(cli,key,return_value=value))
        self.enterContext(patch.object(cli.coach_memory,"headroom",return_value={"pause":False}))
        self.enterContext(patch.object(link,"auth_stamp",return_value=(2,3,4)))
        self.enterContext(patch.object(link,"start_proxy",side_effect=OSError("no test daemon")))
        self.cls=cli.Server
        self.maker=self.enterContext(patch.object(cli,"Server",side_effect=self.server))
        self.answers={}
    def server(self,exe,folder):
        s=self.cls.__new__(self.cls)
        s.n=0
        s.work=Path(folder)/"empty"
        s.close=Mock()
        self.made.append(s)
        def send(obj):
            if obj["method"]=="initialized":return
            self.methods.append((obj["method"],obj["params"]))
            x=self.answers.get(obj["method"],{"result":{
                "initialize":{},"account/read":dict(account=dict(type="chatgpt",email="synthetic@example.invalid")),
                "thread/read":idle(status="notLoaded"),"thread/turns/list":dict(data=[]),
                "thread/start":idle(),"thread/name/set":{},"thread/resume":idle()}.get(obj["method"],{})})
            s.reply=dict(x,id=obj["id"])
        s.send=send
        s.recv=lambda *_:s.reply
        return s
    def names(self):return [method for method,_ in self.methods if not method in ("initialize","account/read")]
    def test_check_existing_session_does_not_send(self):
        res=link.prepare_session(data(),yes)
        self.assertTrue(res["ok"])
        self.assertIn("未发送",res["message"])
        self.assertEqual(self.names(),["thread/read","thread/turns/list","thread/resume"])
        p=dict(self.methods)
        self.assertFalse(p["thread/read"]["includeTurns"])
        self.assertEqual(p["thread/turns/list"]["itemsView"],"notLoaded")
        self.assertEqual(p["thread/turns/list"]["limit"],1)
        self.assertTrue(p["thread/resume"]["excludeTurns"])
        self.made[0].close.assert_called_once()
    def test_new_session_has_to_survive_a_fresh_connection_first(self):
        for scope in ("match","lobby"):
            self.methods.clear();self.made.clear()
            res=link.prepare_session(data(True,scope),yes)
            self.assertEqual(res["target"],TARGET)
            self.assertEqual(self.names(),["thread/start","thread/name/set","thread/read","thread/turns/list","thread/resume"])
            self.assertEqual(len(self.made),2)
            p=dict(self.methods)
            for n in ("thread/start","thread/resume"):
                self.assertEqual((p[n]["sandbox"],p[n]["approvalPolicy"],p[n]["modelProvider"]),("read-only","never","openai"))
            self.assertFalse(p["thread/start"]["ephemeral"])
            self.assertEqual(p["thread/name/set"]["threadId"],TARGET)
            self.assertEqual(p["thread/resume"]["threadId"],TARGET)
            for s in self.made:s.close.assert_called_once()
            self.assertNotIn("example.invalid",str(res))
    def test_writer_error_from_real_rpc_layer_surfaces_without_details(self):
        self.answers["thread/resume"]={"error":{"code":-32600,"message":"thread "+TARGET+" already has an active writer (sensitive)"}}
        with self.assertRaisesRegex(link.RelayError,"占用.*未发送") as cm:link.prepare_session(data(),yes)
        for value in ("sensitive",TARGET,"核对 ID"):self.assertNotIn(value,str(cm.exception))
        self.assertEqual(self.names(),["thread/read","thread/turns/list","thread/resume"])
    def test_preflight_during_dispatch_is_distinct_from_missing_reply(self):
        self.answers["thread/resume"]={"error":{"code":-32600,"message":"thread "+TARGET+" already has an active writer"}}
        with self.assertRaisesRegex(link.NotSent,"占用"):
            link.codex_send(self.server("",self.sandbox),TARGET,"unsent",False,yes)
        self.assertFalse(any(name.startswith("turn/") for name in self.names()))
        self.answers={"turn/start":{"error":{"code":-32600,"message":"already has an active writer"}}}
        with self.assertRaises(Exception) as cm:link.codex_send(self.server("",self.sandbox),TARGET,"unknown",False,yes)
        self.assertNotIsInstance(cm.exception,link.NotSent)
        self.assertEqual(self.names().count("turn/start"),1)
    def test_unsupported_missing_permission_and_unstarted_are_distinguishable(self):
        for mth,code,msg,hint in [("thread/read",-32600,"no rollout found for thread id","找不到"),
                ("thread/turns/list",-32600,"thread is not materialized yet","尚未"),
                ("thread/resume",-32602,"invalid params","版本"),
                ("thread/resume",-32603,"Access is denied","权限"),
                ("thread/resume",-32600,"other service fault","续接")]:
            self.answers={mth:{"error":{"code":code,"message":msg+" PRIVATE"}}}
            with self.assertRaisesRegex(link.RelayError,hint) as cm:link.prepare_session(data(),yes)
            self.assertNotIn("PRIVATE",str(cm.exception))
        self.assertFalse(any(name.startswith("turn/") for name in self.names()))
    def test_strict_no_text_or_auto_creation_on_bad_target(self):
        for edit in [dict(confirmed=1),dict(room="bad"),dict(provider="codex-live"),dict(action="check"),
                     dict(target=""),dict(target="garbage"),dict(text="untrusted"),dict(action="new-codex")]:
            with self.assertRaises(link.RelayError):link.prepare_session(dict(data(),**edit),yes)
        with self.assertRaises(link.RelayError):link.prepare_session(data(True),lambda:False)
        with link.BUSY,self.assertRaises(link.RelayError):link.prepare_session(data(True),yes)
        self.maker.assert_not_called()
    def test_bad_controls_or_wrong_target_fail_closed(self):
        for bad in [idle(OTHER),idle(status="active"),dict(idle(),sandbox=dict(type="workspaceWrite")),
                    dict(idle(),sandbox=dict(type="readOnly",networkAccess=True)),dict(idle(),approvalPolicy="on-request"),
                    dict(idle(),modelProvider="other"),dict(idle(),thread=dict(idle()["thread"],ephemeral=True))]:
            self.answers={"thread/resume":{"result":bad}}
            with self.assertRaises(link.RelayError):link.prepare_session(data(),yes)
        self.assertFalse(any(name.startswith("turn/") for name in self.names()))
    def test_new_session_never_resumes_wrong_or_nonempty_target(self):
        for method,r in [("thread/start",dict(idle(),approvalPolicy="on-request")),
                        ("thread/read",idle(OTHER)),("thread/turns/list",dict(data=[dict(id="u",status="completed")]))]:
            self.methods.clear()
            self.answers={method:{"result":r}}
            with self.assertRaises(link.RelayError):link.prepare_session(data(True),yes)
            self.assertNotIn("thread/resume",self.names())
            self.assertFalse(any(name.startswith("turn/") for name in self.names()))
    def test_name_failure_no_retry_or_hidden_fallback(self):
        self.answers["thread/name/set"]={"error":{"code":-32601,"message":"method not found"}}
        with self.assertRaises(link.RelayError):link.prepare_session(data(True),yes)
        self.assertEqual(self.names(),["thread/start","thread/name/set"])
        self.made[0].close.assert_called_once()

class RosterRegression(TestCase):
    def setUp(self):
        import json
        from types import SimpleNamespace
        import match_focus
        self.folder=Path(link.__file__).resolve().parent
        champions=json.loads((self.folder/"game_data.json").read_text("utf8"))["champs"]
        self.data=SimpleNamespace(champs=champions)
        self.focus=match_focus
        self.me=dict(id="Vladimir",is_me=True,level=4)
        self.s=dict(sig="synthetic",t=13,mode="KIWI",me=self.me,
                    allies=[self.me,dict(id="Malphite"),dict(id="Nami")],
                    enemies=[dict(id="Lux",level=5),dict(id="Zed",level=5)])
    def test_no_account_roster_and_pin(self):
        planner=self.focus.Planner(self.data)
        x=planner.update(self.s,{"Lux":["Q"]},{},{},{})
        self.assertEqual(x["partner"]["id"],"Malphite")
        self.assertIn("血池",x["partner"]["how"])
        self.assertTrue(x["risks"][0]["marked"])
        self.assertEqual(x["risks"][0]["skill"],"光之束缚")
        self.assertFalse(x["form"])
        self.assertIsNone(planner.line(self.s,True,"标准"))
        msg=planner.line(self.s,False,"标准")
        self.assertNotIn("胜",msg["text"])
        planner.ack(msg,self.s["t"])
        self.s["t"]=35
        self.assertIsNone(planner.line(self.s,False,"标准"))
        self.s["sig"]="new"
        self.assertNotEqual(x["session"],planner.update(self.s,{},{},{},{})["session"])
    def test_skill_names_are_from_bundled_data(self):
        for cid,hero in self.data.champs.items():
            self.assertEqual([r["name"] for r in self.focus.kit(self.data,cid)],[s["n"] for s in hero["s"]])
    def test_room_model_list_filters_unsupported_modes(self):
        calls=[]
        def rpc(method,params,*rest):
            calls.append(method)
            if "cursor" not in params:
                return dict(data=[dict(model="gpt-hidden",hidden=True)],nextCursor="page2")
            return dict(data=[dict(model="gpt-demo",inputModalities=["text"],
                                   supportedReasoningEfforts=[dict(reasoningEffort="low")])])
        rows=link.model_rows(Mock(rpc=rpc),100,yes)
        self.assertEqual(calls,["model/list","model/list"])
        self.assertEqual([r["model"] for r in rows],["gpt-demo"])
        choice={"model":"gpt-demo","effort":"low"}
        self.assertEqual(link.verify_model(choice,rows),choice)
        with self.assertRaises(link.NotSent):link.verify_model(choice,rows,image=True)
        with self.assertRaises(link.NotSent):link.verify_model(dict(choice,effort="high"),rows)
    def test_version_guards_do_not_drift(self):
        import re
        ui=(self.folder/"ui.html").read_text("utf8")
        server=(self.folder.parent/"lol_coach_pro_v3.py").read_text("utf8")
        rev=re.search(r'out\["coach_revision"\]\s*=\s*([0-9]+)',server).group(1)
        self.assertIn("const COACH_UI_REVISION="+rev+";",ui)
        checks=re.findall(r'\.coach_revision\s*[!=]{2,3}\s*(\w+)',ui)
        self.assertGreaterEqual(len(checks),4)
        self.assertEqual(set(checks),{"COACH_UI_REVISION"})
