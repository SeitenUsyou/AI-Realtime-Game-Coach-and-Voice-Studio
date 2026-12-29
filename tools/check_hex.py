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
