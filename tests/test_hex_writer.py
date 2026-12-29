"""Same ID, same account and no resend after turn/start. Offline only."""
from unittest import TestCase
from unittest.mock import patch,Mock
import io, json,struct
import sys
from pathlib import Path
from contextlib import ExitStack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hex" / "coach_v3"))
import conversation_link as link
import codex_proxy as px
from test_hex_rooms import TARGET, OTHER, idle, data, yes

cli=link.gpt_cli
ACC=dict(type="chatgpt",email="sample@example.invalid")
LOCK=cli.RPCError({"code":-32600,"message":"thread already has an active writer"})

class Fake:
    def __init__(self,shared):
        self.shared=shared
        self.proc=Mock()
        self.proc.poll.return_value=None
        self.closed=0
        self.calls=[]
        self.acc=dict(ACC)
        self.replies={"thread/read":idle(status="idle" if shared else "notLoaded"),"thread/turns/list":{"data":[]},
                      "thread/resume":idle() if shared else LOCK,
                      "turn/start":{"turn":{"id":"t1","status":"completed","items":[{"type":"agentMessage","text":"ok"}]}}}
    def open(self,*_,**kw):
        self.account_ok=True
        if getattr(self,"report_login",None):self.report_login(self.acc)
    def close(self):self.closed+=1
    def rpc(self,k,d,*_,**kw):
        if k=="account/read":return dict(account=self.acc)
        self.calls.append((k,d))
        r=self.replies[k]
        if isinstance(r,Exception):raise r
        return r
    @property
    def turns(self):return [v for k,v in self.calls if k.startswith("turn/")]

class WriterChecks(TestCase):
    def enterContext(self, ctx):
        # Support Python 3.10 as well.
        stack = ExitStack()
        self.addCleanup(stack.close)
        return stack.enter_context(ctx)

    def setUp(self):
        self.private=Fake(False)
        self.proxy=Fake(True)
        for target,key,ret in [(cli,"locate","fake"),(cli,"chatgpt_login",True),(cli.coach_memory,"headroom",{"pause":False}),
                               (cli,"Server",self.private),(link,"auth_stamp",(1,2,3))]:
            self.enterContext(patch.object(target,key,return_value=ret))
        self.spawn=self.enterContext(patch.object(link,"start_proxy",return_value=self.proxy))
    def send(self,**kw):
        return link.send_game("codex-local",TARGET,"synthetic","",yes,**kw)
    def test_shared_check_not_dispatch(self):
        out=link.prepare_session(data(),yes)
        self.assertEqual(out['target'],TARGET)
        self.assertIn("共享",out["message"])
        self.assertFalse(self.private.turns or self.proxy.turns)
        self.assertEqual(self.proxy.closed,1)
    def test_one_turn_same_target_and_idempotency_token(self):
        self.assertTrue(self.send()['ok'])
        self.assertEqual([],self.private.turns)
        self.assertEqual(len(self.proxy.turns),1)
        self.assertEqual(self.proxy.turns[0]["threadId"],TARGET)
        self.assertEqual(self.proxy.turns[0]["sandboxPolicy"]["type"],"readOnly")
        self.assertTrue(self.proxy.turns[0]["clientUserMessageId"])
        self.assertNotIn("turn/steer",dict(self.proxy.calls))
    def test_detail_route_preserves_original_target(self):
        self.assertTrue(self.send(detail=True)['ok'])
        self.assertEqual(self.proxy.turns[0]["threadId"],TARGET)
        self.assertEqual(len(self.proxy.turns[0]["input"]),1)
    def test_warm_reuse_and_disconnect(self):
        w=link.Warm(TARGET)
        try:
            for _ in range(2):self.assertTrue(self.send(warm=w)["ok"])
            self.assertEqual(self.spawn.call_count,1)
            self.assertEqual(self.private.closed,1)
            self.assertEqual(self.proxy.closed,0)
            self.assertEqual(len(self.proxy.turns),2)
        finally:w.close()
        self.assertEqual(self.proxy.closed,1)
    def test_account_mismatch_blocked_before_lookup(self):
        for who in ("wrong@example.invalid",""):
            self.proxy.acc["email"]=who
            with self.assertRaisesRegex(link.NotSent,"账号"):self.send()
            self.assertFalse(self.proxy.calls)
    def test_busy_unloaded_wrong_or_writable_rejected(self):
        for read,head,res in [(idle(status="active"),{"data":[{"status":"inProgress"}]},idle()),
                              (idle(status="notLoaded"),{"data":[]},idle()),
                              (idle(OTHER),{"data":[]},idle()),
                              (idle(),{"data":[]},idle(OTHER)),
                              (idle(),{"data":[]},dict(idle(),sandbox={"type":"workspaceWrite"}))]:
            self.proxy.replies.update({"thread/read":read,"thread/turns/list":head,"thread/resume":res})
            with self.assertRaises(link.NotSent):self.send()
            self.assertFalse(self.proxy.turns)
    def test_transport_error_before_submission_not_sent(self):
        self.spawn.side_effect=OSError("internal")
        with self.assertRaisesRegex(link.NotSent,"占用.*未发送"):self.send()
        self.assertFalse(self.private.turns)
    def test_no_proxy_after_submit_or_timeout(self):
        for cause in [TimeoutError(),LOCK]:
            self.private.replies.update({"thread/resume":idle(),"turn/start":cause})
            with self.assertRaises(link.RelayError) as ctx:self.send()
            self.assertNotIsInstance(ctx.exception,link.NotSent)
            self.spawn.assert_not_called()
    def test_uncertain_shared_never_retries(self):
        self.proxy.replies["turn/start"]=TimeoutError()
        with self.assertRaises(link.RelayError) as ctx:self.send()
        self.assertNotIsInstance(ctx.exception,link.NotSent)
        self.assertEqual(len(self.proxy.turns),1)
        self.assertEqual(self.spawn.call_count,1)
    def test_existing_unlocked_path_and_other_failures(self):
        self.private.replies["thread/resume"]=idle()
        self.assertTrue(self.send()['ok'])
        self.private.replies["thread/resume"]=TimeoutError()
        with self.assertRaises(link.NotSent):self.send()
        self.spawn.assert_not_called()
    def test_drops_expired_before_reconnect(self):
        alive=Mock(return_value=True)
        def late(*_):
            alive.return_value=False
            return self.proxy
        self.spawn.side_effect=late
        with self.assertRaises(link.NotSent):link.send_game("codex-local",TARGET,"F7","",alive)
        self.assertFalse(self.proxy.turns or self.private.turns)
    def test_our_own_idle_lease_released_only_for_same_target(self):
        a,b=link.Warm(TARGET),link.Warm(OTHER)
        first=Fake(False)
        second=Fake(False)
        try:
            a.server,b.server=first,second
            self.private.replies["thread/resume"]=idle()
            self.assertTrue(self.send(detail=True)["ok"])
            self.assertEqual((first.closed,second.closed),(1,0))
            self.spawn.assert_not_called()
        finally:a.close();b.close()

    def reserve(self,room="match"):
        self.addCleanup(link.release_retained)
        return link.prepare_session(dict(data(room=room),action="keep-codex"),yes)
    def test_keep_then_reuse_and_release_same_id(self):
        self.private.replies["thread/resume"]=idle()
        self.assertIn("已保持",self.reserve()["message"])
        self.assertFalse(self.private.turns)
        other=link.Warm(TARGET)
        self.addCleanup(other.close)
        held=link._find_retained(TARGET)
        self.assertIsNotNone(held)
        held.last-=180
        held.expire()
        self.assertIs(held.server,self.private)
        self.assertIn("已保持",link.prepare_session(data(),yes)["message"])
        self.assertTrue(self.send(warm=other)["ok"])
        self.assertEqual(len(self.private.turns),1)
        self.assertIs(held.server,self.private)
        res=link.prepare_session(dict(data(),action="release-codex",target=""),yes)
        self.assertIn("已释放",res["message"])
        self.assertEqual(self.private.closed,1)
        self.assertIsNone(link._find_retained(TARGET))
    def test_keep_shared_reused_by_detail(self):
        self.assertIn("共享",self.reserve("lobby")["message"])
        self.assertFalse(self.proxy.turns)
        self.assertTrue(self.send(detail=True)["ok"])
        self.assertEqual(self.spawn.call_count,1)
        self.assertEqual(len(self.proxy.turns),1)
        self.assertFalse(self.private.turns)
    def test_reject_keep_for_different_side_or_with_draft(self):
        self.reserve()
        with self.assertRaises(link.NotSent):self.reserve("lobby")
        with self.assertRaises(link.NotSent):
            link.prepare_session(dict(data(),action="keep-codex",text="Never send"),yes)
        self.assertFalse(self.proxy.turns)
    def test_direct_retained_changed_account_blocks(self):
        self.private.replies["thread/resume"]=idle()
        self.reserve()
        self.private.acc["email"]="other@example.invalid"
        with self.assertRaisesRegex(link.NotSent,"账号"):self.send()
        self.assertFalse(self.private.turns)
    def test_detail_cannot_overlap_occupied_game_job(self):
        with link._target_slot("codex-local",TARGET):
            with self.assertRaisesRegex(link.NotSent,"已有教练请求"):self.send(detail=True)
            with link._target_slot("codex-local",OTHER):pass
        self.assertFalse(self.private.turns or self.proxy.turns)

class FrameTests(TestCase):
    def test_mask_lengths_and_payload(self):
        for size in [0,1,125,126,65535,65536,4500000]:
            body=b"p"*size
            wire=px._frame(1,body)
            h=2 if size<=125 else 4 if size<=65535 else 10
            self.assertEqual(len(wire),h+4+size)
            self.assertEqual(wire[0],129)
            self.assertTrue(wire[1]&128)
            if h>2:self.assertEqual(int.from_bytes(wire[2:h],"big"),size)
            for i,key in enumerate(wire[h:h+4]):
                self.assertEqual(wire[h+4+i::4],bytes([112^key])*len(body[i::4]))
    def test_ping_in_fragment_and_close(self):
        send=Mock()
        raw=b'\x01\x05{"t":\x89\x01x\x80\x021}\x88\x00'
        self.assertEqual(list(px._messages(io.BytesIO(raw),send)),[{"t":1}])
        send.assert_called_once_with(10,b"x")
    def test_reject_frames_before_unbounded_allocation(self):
        for raw in (b"\x81\x7f"+struct.pack("!Q",px.MAX_MESSAGE+1),b"\x81\x80",b"\x80\x00",b"\xc1\x00",b"\x09\x00"):
            with self.assertRaises(ValueError):list(px._messages(io.BytesIO(raw),Mock()))
    def test_invalid_upgrade_is_rejected(self):
        with self.assertRaises(ValueError):px._upgrade(io.BytesIO(b'HTTP/1.1 101 a\r\nSec-WebSocket-Accept: no\r\n\r\n'),io.BytesIO())


class WaitForWriterTests(TestCase):
    def enterContext(self, ctx):
        # Support Python 3.10 as well.
        stack = ExitStack()
        self.addCleanup(stack.close)
        return stack.enter_context(ctx)

    def setUp(self):
        self.addCleanup(link.release_retained)
        self.server=Fake(False)
        for obj,key,value in [(cli,"locate","fake"),(cli,"chatgpt_login",True),(cli.coach_memory,"headroom",{"pause":False}),(link,"auth_stamp",(1,2,3))]:
            self.enterContext(patch.object(obj,key,return_value=value))
        self.spawn=self.enterContext(patch.object(cli,"Server",return_value=self.server))
        self.proxy=self.enterContext(patch.object(link,"start_proxy",side_effect=AssertionError("no secondary writer")))
    def wait(self,alive=yes,**params):
        req=dict(data(),action="wait-codex")
        req.update(params)
        return link.prepare_session(req,alive)
    def test_release_and_reconnect_without_turn(self):
        def release(*args):
            self.server.replies["thread/resume"]=idle()
            return True
        with patch.object(link,"_writer_pause",side_effect=release) as pause:
            out=self.wait()
        self.assertEqual(out["target"],TARGET)
        self.assertTrue(out["ok"])
        self.assertIn("已保持",out["message"])
        self.assertIsNotNone(link._find_retained(TARGET))
        self.assertEqual(self.spawn.call_count,1)
        self.assertEqual(pause.call_count,1)
        self.assertFalse(self.server.turns)
        self.assertEqual([p["threadId"] for k,p in self.server.calls if k=="thread/resume"],[TARGET,TARGET])
    def test_timeout_unchanged_no_turn(self):
        with patch.object(link,"_writer_pause",return_value=False):
            with self.assertRaisesRegex(link.NotSent,"仍.*占用"):self.wait()
        self.assertEqual(self.server.closed,1)
        self.assertIsNone(link._find_retained(TARGET))
        self.assertFalse(self.server.turns)
    def test_new_turn_blocks_reconnect(self):
        def start(*args):
            self.server.replies["thread/read"]=idle(status="active")
            self.server.replies["thread/turns/list"]={"data":[dict(status="inProgress",id="one")]}
            return True
        with patch.object(link,"_writer_pause",side_effect=start):
            with self.assertRaisesRegex(link.NotSent,"正在工作"):self.wait()
        self.assertEqual(sum(k=="thread/resume" for k,_ in self.server.calls),1)
        self.assertFalse(self.server.turns)
    def test_cancel_no_new_resume(self):
        ok=[True]
        def cancel(*args):ok[0]=False;return False
        with patch.object(link,"_writer_pause",side_effect=cancel):
            with self.assertRaisesRegex(link.NotSent,"取消"):self.wait(lambda:ok[0])
        self.assertIsNone(link._find_retained(TARGET))
        self.assertFalse(self.server.turns)
        self.assertEqual(self.server.closed,1)
    def test_permissions_or_login_never_retried(self):
        self.server.replies["thread/resume"]=RuntimeError("login")
        with patch.object(link,"_writer_pause",side_effect=AssertionError("must not retry")):
            with self.assertRaises(link.NotSent):self.wait()
        self.assertFalse(self.server.turns)
        self.assertEqual(self.server.closed,1)
    def test_different_account_during_recovery(self):
        def change(*args):
            self.server.acc=dict(ACC,email="other@example.invalid")
            self.server.replies["thread/resume"]=idle()
            return True
        with patch.object(link,"_writer_pause",side_effect=change):
            with self.assertRaisesRegex(link.NotSent,"账号"):self.wait()
        self.assertEqual(sum(k=="thread/resume" for k,_ in self.server.calls),1)
        self.assertFalse(self.server.turns)
    def test_lobby_only_and_empty_target(self):
        for extra in (dict(provider="codex-live"),dict(target=""),dict(text="no"),dict(confirmed=False),dict(room="both")):
            with self.assertRaises(link.NotSent):self.wait(**extra)
        self.assertFalse(self.spawn.called)
        self.server.replies["thread/resume"]=idle()
        out=self.wait(room="lobby")
        self.assertEqual(out["target"],TARGET)
        self.assertFalse(self.server.turns)
        self.assertTrue(link.prepare_session(dict(data(room="lobby"),action="release-codex",target=""),yes)["ok"])
        self.assertIsNone(link._find_retained(TARGET))
    def test_one_already_retained(self):
        self.server.replies["thread/resume"]=idle()
        first=self.wait()
        self.assertEqual(first["target"],self.wait()["target"])
        self.assertEqual(self.spawn.call_count,1)
        self.assertFalse(self.server.turns)
    def test_short_wait_and_cancel(self):
        self.assertFalse(link._writer_pause(lambda:False,link.time.monotonic()+300))
        self.assertFalse(link._writer_pause(yes,link.time.monotonic()-1))
