"""A synthetic game, a local F7 and no login, live network, microphone or screenshot."""
from pathlib import Path
from unittest.mock import patch
from contextlib import ExitStack
import os, sys, time, importlib.util, tempfile
public=Path(__file__).resolve().parents[1]
root=public/'hex'
sys.path[:0]=[str(public),str(root)]
blocked=[]
def deny(ev,args):
    # urllib3 checks IPv6 support with a loopback bind on import. No listen or connect.
    if ev == "socket.bind" and args[1][:2] == ("::1", 0):
        return
    if ev in ("socket.connect","socket.getaddrinfo","socket.bind","subprocess.Popen","os.startfile","os.system","webbrowser.open"):
        blocked.append(ev)
        raise AssertionError("blocked "+ev)
with tempfile.TemporaryDirectory(prefix="hex-sample-",ignore_cleanup_errors=True) as d, ExitStack() as st:
    old=Path.cwd()
    os.chdir(d)
    st.callback(os.chdir,old)
    for k in list(os.environ):
        if k.upper().startswith(("MINIMAX","OPENAI","GOOGLE","CODEX","ANTHROPIC","DASHSCOPE","AZURE","AWS","CLAUDE")):del os.environ[k]
    os.environ.update(HOME=d,USERPROFILE=d,LOCALAPPDATA=d,APPDATA=d)
    sys.addaudithook(deny)
    spec=importlib.util.spec_from_file_location("hexcoach",root/"lol_coach_pro_v3.py")
    m=sys.modules[spec.name]=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    st.enter_context(patch.object(m.coach_keys._STORE,'read',return_value=None))
    st.enter_context(patch.object(m.coach_keys._STORE,'write',side_effect=AssertionError("vault")))
    m.load_cfg()
    assert m.DATA_DIR.is_relative_to(d)
    assert not m.cfg["bridge_enabled"] and not m.cfg["auto_enabled"] and not m.cfg["save_shots"]
    assert m.cfg["send_images"]=="game" and not m.cfg["auto_no_images"]
    assert m.cfg["tts_engine"]=="caption" and not m.cfg["deep_enabled"]
    assert m.coach_keys.TARGET.startswith("AI-Game-Coach.Hex/")
    for who in m.role_cards.FILES:m.role_cards.card(who,game=True)
    print("settings and public profiles ok",len(m.role_cards.FILES))
    st.enter_context(patch.object(m.base,"beep",return_value=None))
    st.enter_context(patch.object(m.base,"index_ready",return_value=False))
    st.enter_context(patch.object(m.voice,'say',return_value=False,create=True))
    # Exercise durable consent without the real vault, audio devices or a provider.
    class SyntheticVault:
        def __init__(self): self.data={}
        def read(self,name): return self.data.get(name)
        def write(self,name,value): self.data[name]=value
        def forget(self,name): self.data.pop(name,None)

    with patch.object(m.coach_keys,"_STORE",SyntheticVault()), patch.object(m.route.cloud.Account,"request",side_effect=AssertionError("external speech")) as sends:
        dummy="offline-example-only"
        rev=m.manage_keys(dict(action="save",slot="minimax-game",revision="",key=dummy,space=""))["revision"]
        assert not any(m.speech_access.status().values())
        m.cfg["tts_engine"]="cloud"
        m.restore_speech()
        assert not m.voice.cloud.account
        acct=m.route.cloud.Account(m.cfg,dummy,"","")
        data=dict(actor=m.cfg["char_id"],model=acct.model,preset=acct.preset,stored=rev,accept=True,remember=True)
        assert m.speech_access.save("game",data["actor"],data,acct,"minimax-game")
        assert dummy not in m.CFG_PATH.read_text("utf8")
        m.load_cfg()
        m.restore_speech()
        assert m.voice.cloud.account and m.voice.cloud.account.key==dummy
        other=next(name for name in m.base.CHAR_MAP if name!=data["actor"])
        for actor in (other,data["actor"]):
            assert m.api_cfg(m.Patch(updates={"char_id":actor}))["ok"]
            assert not m.voice.cloud.account
        assert not m.speech_access.status()["game"] and not sends.called
        m.cfg["tts_engine"]="caption"
        m.write_json(m.CFG_PATH,m.cfg)
        print("Scoped speech grant survived restart, role change revoked it, no cloud requests")
    print("health",m.api_health())
    print("chars",len(m.api_characters()),"champs",len(m.api_champs()),"can paint",len(m.page().body))
    print("lobby",m.coach.view()['phase'])
    sample={"activePlayer":dict(summonerName="Fixture",level=5,currentGold=1400,abilities={},championStats={"currentHealth":620,"maxHealth":920}),
         "allPlayers":[dict(summonerName=n,championName=name,rawChampionName="game_character_displayname_"+key,level=5,team=side,items=[],scores={},summonerSpells={}) for n,key,name,side in [('Fixture','Vladimir','猩红收割者','ORDER'),('Other','Ahri','九尾妖狐','CHAOS')]],
         "gameData":dict(gameMode="KIWI",gameTime=27,mapNumber=12),"events":{"Events":[]}}
    assert "Fixture" not in str(m.brain.parse_live(sample,m.data))
    m.coach.tick(sample)
    print("simulated game",m.coach.view()['phase'],m.coach.state['me']['id'])
    print("guide",len(str(m.api_guide("Ahri"))))
    for c in m.data.champs:m.api_guide(c)
    print("all guides ready")
    print("diagnostics",len(m.checks()))
    assert m.coach.playing and m.coach.state['me']['id']=='Vladimir'
    st.enter_context(patch.object(m.capture,"game_image",return_value=m.Image.new('RGB',(750,500))))
    st.enter_context(patch.object(m.card_reader,"recognize",return_value=list(m.data.augments.keys())[:3]))
    start=time.monotonic()
    m.bridge.replace_manual(start)
    m.local_cards(start,m.coach.state["sig"],m.bridge.epoch)
    assert len(m.coach.card["ranking"])==3 and not m.bridge.pending and not m.bridge.cur
    assert not m.coach.aug_took()
    hand=m.coach.aug_book[0]
    rev=hand["revision"]
    assert not m.api_aug(0,1,"wrong-revision")["ok"]
    assert m.api_aug(0,1,rev)["ok"]
    assert not m.api_aug(0,2,rev)["ok"]
    assert m.coach.aug_took()==[hand["cards"][1]["name"]]
    assert m.api_aug(0,1,hand["revision"])["ok"]
    assert not m.coach.aug_took()
    assert not (m.DATA_DIR/"last_shot.jpg").exists()
    before=m.capture.game_image.call_count
    m.local_cards(start-10,m.coach.state["sig"],m.bridge.epoch)
    assert m.capture.game_image.call_count==before
    assert not blocked,blocked
    print("F7 local, no implicit choice, stale action rejected, explicit choice and undo OK")

    # A separate high-level threat used to bypass the per-category mute.
    s=m.coach.state
    s["t"]=42
    s["me"].update(level=4,dead=0)
    s["enemies"][0].update(k=8,level=10,dead=0)
    m.coach.card["ranking"]=[]
    m.coach.opening_until=0.
    m.coach.watch.reset()
    m.coach.watch.cues.started=True
    m.cfg.update(team_intro=False,enemy_alerts=False,voice_enabled=True)
    with patch.object(m.voice,"free",return_value=True),patch.object(m.voice,"say",return_value=True) as speak:
        m.coach.look_out(s)
        speak.assert_not_called()
        assert not m.coach.watch.waiting
        m.cfg["enemy_alerts"]=True
        m.coach.look_out(s)
        assert speak.call_args.args[2]=="盯对手"
        q=dict(text="fixture",src="盯对手",job="",**speak.call_args.kwargs)
        assert not m.voice._stale_reason(q)
        s["me"]["level"]=10
        assert m.voice._stale_reason(q)
        s["me"]["level"]=4
        m.cfg["enemy_alerts"]=False
        assert m.voice._stale_reason(q)
    assert not blocked,blocked
    print("Opponent alert toggle and stale lead guard OK")
    assert m.match_focus.level_notice(m.data,dict(id="Fizz",level=6))=="小鱼人六级了，防大招。"
    assert m.match_focus.level_notice(m.data,dict(id="Fizz",level=7),2)=="小鱼人比你高两级。"
    from unittest.mock import Mock
    v=m.coach_keys
    mem={}
    store=Mock(read=mem.get,write=mem.__setitem__)
    def slot(actor,game,op="lookup-target",**kw):
        return v.conversation(dict(actor=actor,action=op,**kw),actor,lambda:False,match=game)
    with patch.object(v,"_STORE",store):
        slots={}
        for game in (True,False):
            for role in m.role_cards.FILES:
                tid="00000000-1234-4000-8000-%012d"%(len(slots)+1)
                saved=slot(role,game,"bind-target",revision="",provider="codex-local",target=tid,alias="example")
                assert saved["ok"]
                slots[game,role]=tid,saved["revision"]
        assert len(slots)==14
        for (game,role),(tid,rev) in slots.items():
            other=next(t for (g,r),(t,_) in slots.items() if g==game and r!=role)
            for target in (other,slots[not game,role][0]):
                result=slot(role,game,"bind-target",revision=rev,provider="codex-local" if game else "codex-live",target=target,alias="")
                assert not result["ok"] and target not in result["message"]
            rec=slot(role,game)
            assert rec["target"]==tid and rec["revision"]==rev and not rec.get("conflict")
    print("Distinct character rooms and concise level alerts OK")
