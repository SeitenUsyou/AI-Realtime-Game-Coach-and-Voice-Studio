# -*- coding: utf-8 -*-
"""Hex Coach. Read visible game data on loopback. Optional services require explicit user action."""
from __future__ import annotations

import argparse
import atexit
import base64
import ctypes
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent
V3 = ROOT / "coach_v3"
sys.path.insert(0, str(ROOT / "voice_v2"))
sys.path.insert(0, str(V3))


def boot_fail(kind: Any, exc: Any, tb: Any) -> None:
    """窗口是藏起来启动的，起不来时要弹一句话，不能悄悄没反应。"""
    sys.__excepthook__(kind, exc, tb)
    try:
        ctypes.windll.user32.MessageBoxW(None, f"教练没有启动：{kind.__name__} {str(exc)[:200]}", "LoL 副屏教练", 0x40010)
    except (AttributeError, OSError):
        pass


if __name__ == "__main__" and "--quiet" not in sys.argv:
    sys.excepthook = boot_fail

import requests
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from PIL import Image
from pydantic import BaseModel

import base
import brain
from match_session import MatchSession
from lesson_repair import clean_rows
import claude_cli
import gpt_cli
import deep as deep_desk
import deep_read
import speech_text
import speech_route as route
import minimax_workshop as workshop
from starlette.concurrency import run_in_threadpool
import lobby_chat
import lounge_audio as room_audio
import voice_input
import cloud_clips
import conversation_link
import role_cards
import match_chat
import coach_accounts
import coach_keys
import voice_grants
import minimax_billing
import usage_book
import capture
import hotkeys
import card_reader
import watch
import match_focus
from studio import lol as public_live
import secrets
import refdata
MATCH_END, MATCH_RESTRICTED = (), ()
from logbook import Logbook, TRIGGER_CN

try:
    import coach_audio
    import moods as voice_moods
    from session_player import speak as voice_speak
except Exception as _voice_exc:  # 语音文件缺失时，副屏照常用
    voice_moods, voice_speak, _voice_missing = None, None, str(_voice_exc)
else:
    _voice_missing = ""

VERSION = "3.8.2"
EXT_VER = ""
APP_NAME = "LoL 副屏教练 v3"
PAGE_TITLE = "LoL 副屏教练"
HOST, PORT = "127.0.0.1", 9894
LIVE_URL = public_live.DEFAULT_URL
DATA_DIR = base.OUT_DIR / "data"
CACHE_DIR = base.OUT_DIR / "cache"
CFG_PATH = DATA_DIR / "settings.json"
LESSONS_PATH = DATA_DIR / "lessons.json"
SPEED_PATH = DATA_DIR / "speed.json"
for d in (DATA_DIR, CACHE_DIR):
    d.mkdir(parents=True, exist_ok=True)


DEFAULT_CFG: Dict[str, Any] = {
    "team_intro":True,"hard_skills":{},
    "match_gpt":{}, "lobby_gpt":{},
    "match_link":False, "match_pins":{}, **match_chat.match_events.DEFAULTS,
    "speech_grants":{}, **route.DEFAULTS, "master_volume":100, "talk_subtitles":True, "room_subtitles":True, "room_display":"primary", "chat_voice":dict(room_audio.PREF), "voice_enabled": True, "tts_engine": "caption", "char_id": "gemini", "preset": "A", "speed_factor": 1.0, "text_lang": "zh",
    "temperature": 0.85, "top_p": 0.9, "top_k": 10, "bridge_enabled": False, "auto_enabled": False, "freq": "标准", "scale": 1.0,
    "variant": "auto", "keys": dict(brain.DEFAULT_KEYS), "know": {},
    "enemy_alerts":True, "auto_no_images":False, "send_images":"game", "emotion_alpha":.72, "answer_by": "gpt", "gpt_model": "auto", "gpt_effort": "low", "save_shots": False, "claude_model": "claude-sonnet-5-6", "claude_exe": "",
    "deep_enabled": False, "deep_by": "same", "deep_gpt_model": "same", "deep_claude_model": "same", "deep_effort": "medium", "event_rules": {},
}
PATROL_GAP = {"少": 100, "标准": 60, "多": 35}
PRIO = {"ask": 3, "augment": 3, "test": 3, "opening": 2, "death": 2, "patrol": 1, "recap": 1}
JOB_TTL = {"ask": 40, "augment": 40, "test": 40, "opening": 60, "death": 25, "patrol": 15, "recap": 600}
SAY_TTL = {3: 20.0, 2: 12.0, 1: 6.0}

log = Logbook(base.OUT_DIR)
base.log_event = lambda cat, level, msg: log.log(cat, msg, level if level in ("INFO", "WARN", "ERROR") else "INFO")
data = brain.Data(V3)
ref = refdata.Ref(V3, log.log)
cfg: Dict[str, Any] = base.UI_CFG
stop = threading.Event()
lock = threading.RLock()
claude = claude_cli.Claude(cfg, log, CACHE_DIR / "claude", stop)
gpt = gpt_cli.GPT(cfg, log, CACHE_DIR / "codex", stop)
# 第二路：只写副屏的详细分析。自己的进程、自己的队列，写得再久也不挡说话。
deep = deep_desk.Desk(cfg, log, data)
deep.shelf = deep_desk.Shelf(DATA_DIR / "deep_history.jsonl", log)  # 每次深度分析都留一份，随时能往前翻
deep_cfg = deep_desk.View(cfg, deep)
gpt_deep = gpt_cli.GPT(deep_cfg, log, CACHE_DIR / "codex_deep", stop, deep_desk.SYSTEM, deep_desk.LIMIT, "GPT 深度")
claude_deep = claude_cli.Claude(deep_cfg, log, CACHE_DIR / "claude_deep", stop, deep_desk.SYSTEM, deep_desk.LIMIT, "Claude 深度")
gpt_deep.bridge = claude_deep.bridge = deep
deep.clients = {"gpt": gpt_deep, "claude": claude_deep}
write_lock = threading.RLock()


def read_json(p: Path, default: Any) -> Any:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except Exception as e:
        log.error("文件", f"读取 {p.name}", e)
        return default


def write_json(p: Path, obj: Any) -> bool:
    try:
        with write_lock:
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(p)
        return True
    except OSError as e:
        log.error("文件", f"写入 {p.name}", e)
        return False


def load_cfg() -> None:
    cfg.clear()
    cfg.update(json.loads(json.dumps(DEFAULT_CFG)))
    prev={}
    if CFG_PATH.exists():
        prev=read_json(CFG_PATH, {})
        cfg.update({k: v for k, v in prev.items() if k in DEFAULT_CFG})
        # A broken or partial previous file is not a new user granting screenshot access.
        if prev.get("send_images") not in ("never","cards","game"):
            cfg["send_images"]="never"
        if type(cfg.get("auto_no_images")) is not bool:cfg["auto_no_images"]=True
        if type(cfg.get("save_shots")) is not bool:cfg["save_shots"]=False
        if cfg["variant"] in ("brief","text") and "auto_no_images" not in prev:
            cfg["auto_no_images"]=True
        cfg["variant"]="auto"
    if type(cfg.get("team_intro")) is not bool:cfg["team_intro"]=True
    cfg["hard_skills"]=match_focus.clean_marks(data,cfg.get("hard_skills"))
    if type(cfg.get("match_link")) is not bool:cfg["match_link"]=False
    for key in ("match_gpt","lobby_gpt"):
        if not conversation_link.valid_model_choice(cfg.get(key)):cfg[key]={}
    if not isinstance(cfg.get("match_pins"),dict):cfg["match_pins"]={}
    if cfg["match_link"]:cfg["auto_enabled"]=False
    for k in match_chat.match_events.OPTIONS:
        if type(cfg[k]) is not bool:cfg[k]=False
    try:cfg["event_rules"]=match_chat.match_events.check_rules(cfg.get("event_rules",{}))
    except ValueError:
        cfg["event_rules"]={}
        cfg.update(dict.fromkeys(match_chat.match_events.OPTIONS,False))
    route.normalize(cfg,prev)
    if type(cfg.get("master_volume")) is not int or not 0<=cfg["master_volume"]<=100:cfg["master_volume"]=0
    for key in ("room_subtitles","talk_subtitles"):
        if type(cfg.get(key)) is not bool:cfg[key]=True
    if cfg.get("room_display") not in ("primary","active"):cfg["room_display"]="primary"
    cfg["chat_voice"]=room_audio.preferences(prev.get("chat_voice"),base.CHAR_MAP)
    cfg["speech_grants"]=speech_access.receipts()
    if cfg.get("answer_by") not in ("gpt","claude"):cfg.update(answer_by="gpt",bridge_enabled=False)
    cfg["keys"] = {**brain.DEFAULT_KEYS, **(cfg.get("keys") or {})}
    if not CFG_PATH.exists(): write_json(CFG_PATH,cfg)


def port_open(port: int, t: float = 0.3) -> bool:
    return base.is_port_open(HOST, port, t)


# ================================================================ 说话
def outdated_line(src, text):
    if src in {lobby_chat.SOURCE, "试听", "重播", "敌方技能", "盯对手", "赛后复盘"}:
        return False
    return brain.obsolete_purchase(data, coach.state, text)


def log_voice(text,src,*args,**kwargs):
    if src not in (lobby_chat.SOURCE,"阵容配合"):log.say(text,src,*args,**kwargs)


class Voice:
    """排队说话：F6/F7 的回答可以打断别的话，其余的不互相打断；过期的不说。"""

    def __init__(self) -> None:
        self.gate = brain.SpeechGate()
        self.cond = threading.Condition()
        self.queue: List[Dict[str, Any]] = []
        self.preview_lock=threading.Lock()
        self.board=route.subs.Board()
        self.room_board=route.subs.LoungeBoard()
        self.cloud=route.cloud.Session()
        self.outputs=route.device.Outputs(volume=lambda:cfg.get("master_volume",100))
        self.workshop=workshop.Workshop()
        self.clips=cloud_clips.Clips()
        self.input_stop=0
        self.desk_job=""
        self.cur: Optional[Dict[str, Any]] = None
        self.gen = 0
        self.last: Dict[str, Any] = {"at": "", "ok": True, "ms": 0, "text": "", "error": ""}
        self.cache = coach_audio.ShortAudio() if voice_moods else None
        self.off = False
        self.cancelled = {}
        self.mute_epoch = 0

    def invalidate(self, jid: str) -> None:
        if not jid:return
        with self.cond:
            self.room_board.clear(jid)
            self.cancelled[jid]=True
            while len(self.cancelled)>256:self.cancelled.pop(next(iter(self.cancelled)))
            self.queue=[x for x in self.queue if x["job"]!=jid]
            if self.cur and self.cur["job"]==jid:
                self.gen+=1

    def _stale_reason(self, q):
        if q.get("src") in ("阵容配合","敌方技能","盯对手") and q.get("match_epoch") is not None:
            snap=coach.state or {}
            if not coach.playing or not snap or snap.get("me",{}).get("dead"):
                return "已阵亡或局面已结束"
            guard=q.get("cue_guard") or {}
            if guard.get("session") and guard["session"]!=coach.practice.token:return "阵容已切换"
            if guard.get("form") and not cfg.get("scout",True):return "已关闭战绩参考"
            if guard.get("slot") and guard["slot"] not in cfg.get("hard_skills",{}).get(guard["id"],[]):return "已取消难点"
            if guard.get("id") and not any(p["id"]==guard["id"] and not p.get("dead")
                    for p in snap.get(guard.get("side","enemies"),[])):return "该英雄已不在场"
            if guard.get("watch"):
                target=next((p for p in snap["enemies"] if p["id"]==guard["id"]),None)
                if not target:return "目标已离场"
                items={item["n"] for item in coach.watch.bigs(target)}
                if not coach.watch._valid(guard["watch"],target,snap["me"],items):return "对手的局面已经变化"
            if coach.comparing(snap):return "先比较强化"
            if any(v.get("trigger") in ("ask","augment") and not v.get("void") and not v.get("answered")
                   for v in [bridge.cur or {},*list(bridge.pending)]):return "主动提问优先"
            if guard.get("slot") and coach.fighting():return "交战中跳过练习"
            if q["src"]=="阵容配合":
                if not cfg.get("team_intro") or coach.fighting() or snap.get("t",0)>70:
                    return "开局介绍已过时"
            elif not cfg.get("enemy_alerts",True):return "已关闭技能提醒"
        # 截止时间管能否开口。已经开始的声音仍由主动静音、换局等事件打断。
        if q.get("src")==lobby_chat.SOURCE and lobby_blocked():
            return "已进入准备、选人或对局"
        if q.get("mute_epoch", self.mute_epoch) != self.mute_epoch or q["job"] in self.cancelled:
            return "播报已取消"
        if q.get("match_epoch") is not None and q["match_epoch"] != bridge.epoch:
            return "对局或回答来源已切换"
        if q.get("until") is not None and time.monotonic() >= q["until"]:
            return "开口前已过期"
        if q.get("death_count") is not None:
            me = (coach.state or {}).get("me", {})
            if not me.get("dead") or q["death_count"] != len(coach.tr.deaths):
                return "本次阵亡已结束"
        if outdated_line(q["src"], q["text"]):
            return "装备已合成或升级"
        return ""

    def later(self, epoch, args, window):
        if self.mute_epoch == epoch:
            self.say(*args, **window)

    def say(self, text: str, prio: int, src: str, topic: str = "", mood: str = "", job: str = "", force: bool = False, limit: int = 60, again: bool = True, *,
            until=None, match_epoch=None, death_count=None, mute_epoch=None, chat_audio=None, cue_guard=None) -> bool:
        if mute_epoch is None:
            mute_epoch = self.mute_epoch
        now = time.monotonic()
        deadline = now + SAY_TTL.get(prio, 12.0)
        window = dict(until=deadline if until is None else min(until, deadline),
                      match_epoch=match_epoch, death_count=death_count, mute_epoch=mute_epoch)
        if cue_guard is not None:window["cue_guard"]=cue_guard
        reason = self._stale_reason(dict(text=text, src=src, job=job, **window))
        if reason:
            log_voice(brain.clean_line(text)[0], src, False, reason, job=job)
            return False
        fight = coach.fighting()
        self.gate.freq = cfg.get("freq", "标准")
        r = self.gate.check(text, prio, now, fight, topic, limit)
        if force and not r["ok"] and len(r["text"]) >= 3:
            r["ok"] = True
        if r["ok"] and not force and not cfg.get("voice_enabled", True):
            r.update(ok=False, reason="语音关着")
        if r["ok"] and not self.off and not route.can_caption(self,chat_audio or cfg):
            state=self.outputs.current((chat_audio or cfg).get("audio_output",route.device.NONE),True)
            if not state["ready"]:
                self.hush()
                log_voice(r["text"],src,False,state["message"],job=job)
                return False
        if not r["ok"] and r.get("wait") and prio == 2 and (job or topic == "augment") and again:
            delay = r["wait"] + 0.2
            if time.monotonic() + delay >= window["until"]:
                log_voice(r["text"], src, False, "等到可播时已过期", job=job)
                return False
            args = (text, prio, src, topic, mood, job, force, limit, False)
            t = threading.Timer(delay, self.later, args=(mute_epoch, args, window))
            t.daemon = True
            t.start()
            return True
        if not r["ok"]:
            log_voice(r["text"] or brain.clean_line(text)[0], src, False, r["reason"], job=job)
            return False
        item = {"text": r["text"], "mood": brain.tone(r["text"], r["topic"], mood or r["mood"]), "prio": prio, "src": src, "topic": r["topic"], "job": job, "t": now, "fight": fight, **window}
        item["sensitive"]=route.cloud.unsafe(text)
        # Freeze ownership before the player starts. Late packets stay with the originating chat.
        item["_bill"]=((chat_audio.get("_bill") or (getattr(lounge,"receipt",None) if lounge.enabled else None) or "desk")
            if chat_audio is not None else "preview" if src=="试听" else
            getattr(coach,"receipt",None) if coach.playing or src==TRIGGER_CN["recap"] else "other")
        if chat_audio is not None:item["chat_audio"]=chat_audio
        with self.cond:
            reason = self._stale_reason(item)
            if reason:
                log_voice(item["text"], src, False, reason, job=job)
                return False
            keep = []
            for q in self.queue:
                if q["prio"] < prio or (q["prio"] == prio and q["src"] == src):
                    log_voice(q["text"], q["src"], False, "被后来更要紧的话顶掉", job=q["job"])
                else:
                    keep.append(q)
            self.queue = keep + [item]
            if prio >= 3 and self.cur and self.cur["prio"] < 3:
                self.gen += 1
            self.cond.notify()
        return True

    def free(self) -> bool:
        """现在开口不会挤掉别人，也不会挨得太近。"""
        return not self.cur and not self.queue and time.monotonic() - self.gate.last_end >= brain.FREQ.get(cfg.get("freq", "标准"), brain.FREQ["标准"])["gap2"]

    def hush(self) -> None:
        with self.cond:
            self.mute_epoch+=1
            self.board.clear()
            self.room_board.clear()
            self.queue.clear()
            self.gen += 1

    def loop(self) -> None:
        while not stop.is_set():
            with self.cond:
                while not self.queue and not stop.is_set():
                    self.cond.wait(0.5)
                if stop.is_set():
                    return
                self.queue.sort(key=lambda q: (-q["prio"], q["t"]))
                q = self.queue.pop(0)
                self.cur, gen = q, self.gen
            prior=self.last
            try:
                if q["job"] in self.cancelled or time.monotonic() > q["until"]:
                    log_voice(q["text"], q["src"], False, "轮到它时已经过时", job=q["job"])
                else:
                    self._play(q, lambda: gen != self.gen or stop.is_set() or (q["src"]==lobby_chat.SOURCE and lobby_blocked()) or (q["src"] == "试听" and coach.playing))
            except Exception as e:
                if gen==self.gen and not stop.is_set():
                    self.last=dict(at=time.strftime("%H:%M:%S"),ok=False,ms=0,text=q["text"],source=q["src"],
                                   error="播报组件异常，请检查语音设置 · "+type(e).__name__)
                log.log("语音", "播放失败 · "+type(e).__name__, "ERROR")
            finally:
                reader=(q.get("chat_audio") or {}).get("_reading")
                if reader:
                    reader["played"]=bool(q.get("started") and self.last is not prior and self.last.get("ok")
                        and not self.last.get("text_only") and not self.last.get("fallback") and gen==self.gen)
                    reader["done"].set()
                self.cur = None
                if q.get("started"):
                    self.gate.last_end = time.monotonic()

    def _play(self, q: Dict[str, Any], halted: Any) -> None:
        discarded = False

        def should_stop():
            # 流式和缓存播放器均在首次写入设备前调用。拒绝后不可重新变为有效。
            nonlocal discarded
            if discarded or halted():
                return True
            if q.get("started"):
                return False
            reason = self._stale_reason(q)
            if reason:
                discarded = True
                log_voice(q["text"], q["src"], False, reason, job=q["job"])
            return discarded

        if should_stop():
            return
        if self.off:
            log_voice(q["text"], q["src"], True, "静音自检，没有真的出声", job=q["job"])
            log.job(q["job"], "silent_test", silent_test=True) if q["job"] else None
            return
        chat_audio=q.get("chat_audio")
        cid = (chat_audio or cfg).get("char_id", "gemini")
        with self.cond:
            if should_stop():return
            settings=dict(chat_audio) if chat_audio else {k:cfg.get(k) for k in route.CHOICES}
            selected=(chat_audio or cfg).get('audio_output',route.device.NONE)
            if cfg.get("master_volume",100)==0:
                # Preserve subtitles, skip new synthesis. A request already in flight can still be billed.
                settings.update(tts_engine="caption",blip="quiet")
        try:
            sink=self.outputs.bind(selected,should_stop)
        except route.device.DeviceError as exc:
            if route.can_caption(self,settings):
                sink=None
            elif not should_stop():
                self.hush()
                self.last=dict(at=time.strftime("%H:%M:%S"),ok=False,ms=0,text=q['text'],
                               source=q['src'],error=str(exc))
                log_voice(q["text"],q["src"],False,str(exc),job=q["job"])
                return
            else:return
        if should_stop():return
        t0 = time.monotonic()

        mood = voice_moods.coach_tone(q["text"], q["mood"], source=q["src"], topic=q["topic"], char=cid) if voice_moods else q["mood"]
        adaptive = q["src"] != "试听"
        if q["src"] == "重播" and self.last.get("text") == q["text"]:
            mood = self.last.get("mood") or mood
            adaptive = self.last.get("adaptive", self.last.get("source") != "试听")

        actual,strength="natural",0.
        def subtitle(voiced):
            with self.cond:
                if q.get("captioned") or should_stop():return
                if chat_audio:
                    if not cfg.get("room_subtitles",True) or lobby_blocked():return
                    self.room_board.publish_chat(q["job"],q["text"],{**settings,"speed_factor":cfg.get("speed_factor",1)},voiced)
                else:
                    if voiced and not cfg.get("talk_subtitles",True):return
                    self.caption_job=q["job"]
                    self.board.publish(q["text"],settings,q.get("until"))
                q["captioned"]=True
        def started(ms: int) -> None:
            # 设备接受首块后才记录开始，包含合成和回退耗时。
            ms=max(ms,round((time.monotonic()-t0)*1000))
            q["onset_ms"]=ms
            q["started"] = True
            if halted():return
            subtitle(True)
            if q["src"]!="试听":self.gate.spoken(q["text"], q["topic"], time.monotonic())
            if q["job"]:
                log.job(q["job"], "speak")
            log_voice(q["text"], q["src"], True, job=q["job"], ms=ms, wait_ms=int((t0 - q["t"]) * 1000), fight=q["fight"], mood=mood, actual_mood=actual, emo_alpha=strength)

        if settings['tts_engine']!='indextts25':
            settings['clip_label']='局外聊天' if chat_audio else '试听' if q["src"]=='试听' else '教练'
            settings['sensitive']=q.get('sensitive',False)
            settings['_charge']=lambda model,line,custom:usage_book.attempt(q.get("_bill"),model,line,custom,settings.get("_answer"))
            def publish(audible):
                with self.cond:
                    if should_stop():return False
                    subtitle(False)
                    q["caption_only"]=not audible
                    if audible:
                        started(max(1,round((time.monotonic()-t0)*1000)))
                    else:
                        q["started"]=True
                        if q["src"]!="试听":self.gate.spoken(q["text"],q["topic"],time.monotonic())
                        log_voice(q['text'],q['src'],False,"字幕已显示，未发声",job=q['job'])
                    return True
            settings['publish']=publish
            r=route.play(self,settings,brain.say_form(q['text']),should_stop,started,sink)
            if discarded or halted() or r.get("stopped"):return
            err=r.get('error') or ('' if r.get('ok') else '没有声音返回')
            fallback=r.get('fallback','')
            self.last=dict(at=time.strftime("%H:%M:%S"),ok=bool(r['ok']),ms=q.get('onset_ms',0),
                text=q['text'],error=err,source=q['src'],mode=r.get('used_mode'),
                label=r.get('voice_label',''),fallback=fallback,cached=False,text_only=bool(r.get("text_only")))
            if fallback:log.log("语音","使用字幕 · "+fallback,"WARN")
            if not r['ok']:
                if route.device.NOT_READY in err:self.hush()
                if not q.get('started'):log_voice(q['text'],q['src'],False,err,job=q['job'])
                log.log("语音",err,"ERROR")
            return
        err = ""
        wav=room_audio.reference(base,cfg,settings) if chat_audio else base.get_active_ref()[0]
        if voice_speak is None:
            err = f"voice_v2 没有载入：{_voice_missing}"
        elif not base.index_ready():
            err = "语音引擎还没准备好（端口 9886）"
        elif not os.path.isfile(wav):
            err = f"参考音频不在：{Path(wav).name}"
        else:
            payload = {"text": speech_text.prepare(brain.say_form(q["text"])), "mood": mood, "spk_audio_prompt": wav, "lang": "ZH", "emo_alpha": float(cfg.get("emotion_alpha",.72)), "duration_factor": voice_moods.SPEED.get(mood, 1.0) / min(1.3, max(.75, float(cfg.get("speed_factor",1))))}
            # 由原始设置计算一次，连按重播也不会再衰减混合比例。
            actual = voice_moods.tune(payload, base.ASSETS, cid, adaptive=adaptive)
            strength = 0.0 if actual == "natural" else payload["emo_alpha"]
            r=self.cache.speak(base.INDEXTTS_URL,payload,should_stop,started,sink=sink,stream=voice_speak)
            if discarded or halted() or r.get("stopped"):return
            self.last = {"at": time.strftime("%H:%M:%S"), "ok": r["ok"] or r["stopped"], "ms": q.get("onset_ms",r["first_ms"]), "mode":"indextts25", "text": q["text"], "error": r["error"], "mood": mood,"actual_mood":actual,"emo_alpha":strength,"adaptive":adaptive,"cached":r.get("cached",False),"source":q["src"]}
            if not chat_audio and r.get("gap", 0) >= 0.4:
                log.log("语音", f"这句中间停了 {r['gap']:.1f} 秒：{q['text'][:30]}", "WARN", job=q["job"])
            if r["ok"] or r["stopped"]:
                return
            err = r["error"] or "没有声音返回"
        if route.device.NOT_READY in err:self.hush()
        self.last = {"at": time.strftime("%H:%M:%S"), "ok": False, "ms": 0, "text": q["text"], "error": err, "source": q["src"]}
        log_voice(q["text"], q["src"], False, f"语音没出来：{err}", job=q["job"])
        log.log("语音", err, "ERROR")


# ================================================================ 屏幕
def shot(kind: str) -> Optional[Image.Image]:
    if kind in ("opening","patrol","death"):
        # 仅在明确允许游戏图像的自动问答中调用。验证可见客户区及遮挡，不截桌面。
        return capture.game_image("auto_game",base.AUGMENT_CROP_BOX,allow_visible=True)
    if kind=="augment" and cfg.get("send_images")=="game":
        return capture.game_image("augment_full",base.AUGMENT_CROP_BOX,allow_visible=True)
    return capture.game_image(kind, base.AUGMENT_CROP_BOX)

def to_jpeg(img: Image.Image, width: int, quality: int) -> bytes:
    """保留原分辨率。大文件只改变编码质量，不做像素缩放。"""
    for q in (quality,87,78,68):
        buf=io.BytesIO()
        img.convert("RGB").save(buf,"JPEG",quality=q,subsampling=0 if q>=90 else 2)
        result=buf.getvalue()
        if len(result)<=4900000:return result
    raise ValueError("原图超过接口可发送的大小")


def auto_variant():
    selected=cfg.get("variant","auto")
    if selected in ("text","brief"):return selected
    return "image" if cfg.get("send_images")=="game" and not cfg.get("auto_no_images",False) else "text"


# ================================================================ 发给 Gemini、收回回复
# 牌在第几个位置，怎么说。三张和四张分开。
SPOTS = {3: ("左边", "中间", "右边"), 4: ("最左边", "左二", "右二", "最右边")}
SPOT_WORD = r"(?:最?左边第[一二三四]张|最?右边第[一二三四]张|[左右]起第[一二三四]张|第[一二三四]张|最?[左右](?:边|侧|面)|中间(?:偏[左右])?|[左右][一二])"


class Bridge:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.pending: List[Dict[str, Any]] = []
        self.cur: Optional[Dict[str, Any]] = None
        self.old: Dict[str, str] = {}  # 已作废的提问编号 → 原因
        self.preempt = False
        self.ext: Dict[str, Any] = {"t": -99.0, "ver": "", "ready": False, "title": "", "busy": False, "new_t": -99.0, "health": {}}
        self.error = ""
        self.voiced: Dict[str, str] = {}
        self.say_lock = threading.RLock()  # 首句和完整回答可能同时到，一次只处理一个
        self.sent = 0
        self.model = ""
        self.slow = False
        self.last_manual = ""
        self.last_manual_at = 0.0
        self.epoch = 0
        self.lag: List[float] = []  # 最近几次从发出到出现第一个字的秒数

    def connected(self) -> bool:
        return time.monotonic() - self.ext["t"] < 8

    def by(self) -> str:
        if cfg.get("match_link"):return "match"
        requested=cfg.get("answer_by","gpt")
        return requested if requested in ("gpt","claude") else "gpt"

    def who(self) -> str:
        return {"gpt":"GPT","claude":"Claude","gemini":"Gemini","match":"局内专用对话"}[self.by()]

    def ready(self) -> bool:
        by=self.by()
        if by=="match":return game_room.ready()
        return bool(cfg.get("bridge_enabled",True) and (gpt.ready() if by=="gpt" else
                    claude.ready() if by=="claude" else self.connected() and self.ext["ready"]))

    def clear(self, why: str, keep_recap=False) -> None:
        with self.lock:
            self.epoch+=1
            for j in list(self.pending):
                if keep_recap and j["trigger"]=="recap":continue
                self.pending.remove(j)
                self._void(j,why)
            if self.cur and not self.cur.get("void") and not (keep_recap and self.cur["trigger"]=="recap"):
                self.cur["void"]=True
                self._void(self.cur,why)
                self.preempt=self.cur.get("by")=="gemini"

    def replace_manual(self,pressed):
        """重新选牌时，先停掉旧答案。即使新截图失败也不能再播上一组。"""
        with self.lock:
            if pressed<self.last_manual_at:return False
            self.last_manual_at=pressed
            voice.invalidate(self.last_manual)
            self.last_manual=""
            for job in list(self.pending)+([self.cur] if self.cur else []):
                if not job.get("void") and job["trigger"] in ("ask","augment"):
                    job["void"]=True
                    self._void(job,"已再次按下提问键")
                    if job is self.cur:
                        job["sent_t"]=time.monotonic()
                        self.preempt=job.get("by")=="gemini"
                    else:self.pending.remove(job)
            return True

    def expire_choice(self):
        with self.lock:
            for job in list(self.pending)+([self.cur] if self.cur else []):
                if not job.get("void") and job.get("from_death") and job["trigger"]=="death":
                    job["void"]=True
                    self._void(job,"已复活，上一轮阵亡提示已过期")
                    if job is self.cur:
                        self.preempt=job.get("by")=="gemini"
                    elif job in self.pending:
                        self.pending.remove(job)

    def _tidy(self, now: float) -> None:
        """清掉答不回来的和放太久的。调用时已经拿着锁。"""
        if self.cur and not self.cur.get("void") and self.cur.get("until",now+1)<now and self.cur["trigger"]=="augment":
            self.cur["void"]=True
            self._void(self.cur,"这轮选牌已过期")
            self.preempt=self.cur.get("by")=="gemini"
        if self.cur and now - self.cur["sent_t"] > (75 if not self.cur.get("void") else 8):
            if not self.cur.get("void"):
                self.error = "上一次提问 75 秒没有回来，已放弃"
                log.close_job(self.cur["id"], "超时", self.error)
                key_finish(self.cur,self.error,False)
                self.old[self.cur["id"]] = "超时"
                self._score(self.cur, 0, False)
            self.cur = None
        for q in list(self.pending):
            if now > q["until"]:
                self.pending.remove(q)
                self._void(q, "等太久，内容已经过时")

    @staticmethod
    def _score(job: Dict[str, Any], sec: float, ok: bool = True) -> None:
        if job.get("by") == "gemini":  # 问法快慢只和 Gemini 比
            coach.picker.add(job["variant"], sec, ok=ok)

    def _pop(self, now: float, by: str) -> Dict[str, Any]:
        job = self.pending.pop(0)
        job["sent_t"], job["by"] = now, by
        self.cur, self.preempt = job, False
        self.sent += 1
        return job

    def take(self, ready: bool, by: str="claude") -> Optional[Dict[str, Any]]:
        """本地客户端依次领取同一调度器里的任务。"""
        now = time.monotonic()
        with self.lock:
            self._tidy(now)
            if self.cur or not ready or not self.pending or self.by() != by or not cfg.get("bridge_enabled", True):
                return None
            job = self._pop(now, by)
        log.job(job["id"], "picked", by=by)
        return job

    def submit(self, job: Dict[str, Any]) -> bool:
        p, now = PRIO[job["trigger"]], time.monotonic()
        with self.lock:
            if job.get("epoch",self.epoch)!=self.epoch:return False
            log.job(job["id"], "queued", trigger=job["trigger"], game_clock=job.get("game_clock"), pressed=job.get("pressed"), ocr_at=job.get("ocr_at"), variant=job["variant"], chars=len(job["prompt"]), img_kb=round(len(job["img_b64"])*3/4096),screen_note=job.get("screen_note","纯文字"),provider=job.get("provider",""))
            manual=job["trigger"] in ("ask","augment")
            if manual:
                if job.get("pressed",now)<self.last_manual_at:
                    self._void(job,"旧截图晚到")
                    return False
                voice.invalidate(self.last_manual)
                self.last_manual=job["id"]
                self.last_manual_at=job.get("pressed",now)
            for q in list(self.pending):
                if PRIO[q["trigger"]] <= p and q["trigger"]!="recap":
                    self._void(q,"新问题替代旧问题")
                    self.pending.remove(q)
            job["until"]=now+JOB_TTL[job["trigger"]]
            self.pending.append(job)
            self.pending.sort(key=lambda q:-PRIO[q["trigger"]])
            active=self.cur
            if active and not active.get("void") and (PRIO[active["trigger"]]<p or
                        (manual and active["trigger"] in ("ask","augment"))):
                active["void"]=True
                self._void(active,"让位给"+TRIGGER_CN[job["trigger"]])
                active["sent_t"]=now
                self.preempt=active["by"]=="gemini"
            return True

    def _void(self, job: Dict[str, Any], why: str) -> None:
        voice.invalidate(job["id"])
        if job["trigger"] in ("ask","augment") and job["id"]==self.last_manual:
            msg=why
            if why in ("这轮选牌已过期","等太久，内容已经过时"):
                msg="这轮比强化已超时，请再点一次「比强化」" if job["trigger"]=="augment" else "提问超时，请重试"
                coach.banner(msg,"warn")
            key_finish(job,msg,False)
        self.old[job["id"]] = why
        while len(self.old) > 60:
            self.old.pop(next(iter(self.old)))
        log.close_job(job["id"], "作废", why)

    def poll(self, ext: str, ready: bool, busy: bool, title: str, health: Dict[str, Any]) -> Dict[str, Any]:
        now = time.monotonic()
        with self.lock:
            new = ext.startswith("3")
            if new:
                self.ext["new_t"] = now
            elif now - self.ext["new_t"] < 10:  # 新旧插件同时开着：只让新的干活
                return {"has_job": False, "preempt": False, "job": None, "note": "新版插件在工作"}
            if not self.connected():
                log.log("插件", f"已连上插件 {ext or '1.0'}", ready=ready)
            if health.get("code") and health.get("code") != self.ext["health"].get("code"):
                log.log("插件", f"网页状态：{health.get('text', '')}", "INFO" if health["code"] == "ok" else "WARN", detail=health)
            model = re.search(r"模型 ([^，]+)", health.get("text", ""))
            if model and model.group(1) != self.model:
                self.model = model.group(1)
                log.log("插件", f"Gemini 现在用的模型：{self.model}")
            self.ext.update(t=now, ver=ext or "1.0", ready=ready, title=title[:60], busy=busy, health=health)
            self._tidy(now)
            if (self.cur["by"] if self.cur else self.by()) != "gemini":
                return {"has_job":False,"preempt":False,"job":None,"note":"当前由 "+self.who()+" 回答"}
            if self.preempt:
                self.preempt = False
                return {"has_job": False, "preempt": True, "job": None}
            if self.cur or busy or not ready or not self.pending or not cfg.get("bridge_enabled", True):
                return {"has_job": False, "preempt": False, "job": None}
            job = self._pop(now, "gemini")
        log.job(job["id"], "picked")
        out = {k: job[k] for k in ("id", "mode", "trigger", "priority", "prompt", "img_b64", "mime", "created_at")}
        if job.get("rules"):
            out["prompt"] = job["rules"] + "\n\n" + job["prompt"]
        return {"has_job": True, "preempt": False, "job": out}

    def stage(self, jid: str, stage: str, detail: str = "") -> None:
        if stage=="injected" and "没看到图片预览" in detail:
            log.job(jid,stage,screen_note="仅文字 · 插件未能附图",img_kb=0)
        else:log.job(jid,stage)
        if stage == "retry":  # 插件刷新了卡住的页面，正在重发，多等一会儿
            with self.lock:
                if self.cur and self.cur["id"] == jid:
                    self.cur["sent_t"] = time.monotonic()
        t = (log.jobs.get(jid) or {}).get("t", {})
        if stage == "first_text" and "injected" in t and "first_text" in t and self.cur and self.cur.get("by") == "gemini":
            self.lag = (self.lag + [t["first_text"] - t["injected"]])[-3:]
            if len(self.lag) == 3 and min(self.lag) > 20 and not self.slow:
                self.slow = True
                log.log("插件", f"Gemini 连续三次等了 {'、'.join(f'{x:.0f}' for x in self.lag)} 秒才开始写", "WARN")
            elif self.lag[-1] <= 20:
                self.slow = False
        if detail:
            log.log("插件", detail, job=jid)

    def alive(self, jid: str) -> Optional[Dict[str, Any]]:
        with self.lock:
            if self.cur and self.cur["id"] == jid and not self.cur.get("void"):
                if self.cur["trigger"] in ("ask","augment") and jid!=self.last_manual:return None
                if self.cur["trigger"]=="augment" and time.monotonic()>self.cur["until"]:
                    self.cur["void"]=True
                    self._void(self.cur,"这轮选牌已过期")
                    self.preempt=self.cur.get("by")=="gemini"
                    return None
                return self.cur
        return None

    def voice(self, jid: str, text: str) -> str:
        with self.say_lock:
            return self._voice(jid, text)

    def _voice(self, jid: str, text: str) -> str:
        job = self.alive(jid)
        if not job:
            log.log("回复", f"丢掉一句旧话（{self.old.get(jid, '编号不认识')}）：{text[:40]}", "WARN", job=jid)
            return "stale"
        if job["trigger"]=="test":return "ok"
        if jid in self.voiced:
            return "dup"
        if job["trigger"]=="augment" and not job.get("verified"):
            # 不等三张全写完：首句明确只推荐一张、而且这张本机认得，就先说。最后排序对不上时 reply 会更正。
            with self.lock:
                gate=job.get("ocr_wait")
                if gate and not gate.is_set():
                    job["held"]=text  # 本机还在认牌，认完马上回来说
                    return "hold"
            pick=self.first_pick(job,text)
            if not pick:return "hold"
            job["early_pick"]=pick
        if job["trigger"]=="augment" and job.get("ocr"):
            hits=[name for name in job["ocr"] if name in text]
            if not hits:return "hold"
            # 只把本机核实过的方向读出来。多张牌的建议等完整排序，避免把反例当作首选。
            if len(hits)!=1 and not job.get("verified"):return "hold"
            if len(hits)==1 and len(job["ocr"]) in SPOTS:
                pos=SPOTS[len(job["ocr"])][job["ocr"].index(hits[0])]
                text=re.sub(r"(选|拿|点|首推|推荐)"+SPOT_WORD+r"?的?，?(?=[「【“\s]*"+re.escape(hits[0])+")",lambda m:m[1]+pos+"的",text,count=1)
        if not coach.speak_reply(job,text):
            job["unspoken"]=True
            return "silent"
        job["unspoken"]=False
        self.voiced[jid] = text
        while len(self.voiced) > 60:
            self.voiced.pop(next(iter(self.voiced)))
        log.job(jid, "voice")
        t = log.jobs[jid]["t"]
        if job["trigger"] in ("death", "patrol") and "picked" in t:
            self._score(job, t["voice"] - t["picked"])
            write_json(SPEED_PATH, coach.picker.s)
        return "ok"

    @staticmethod
    def first_pick(job: Dict[str, Any], text: str) -> str:
        """首句开头就推荐的那一张。别的牌也提到了、或牌名对不上，返回空，等完整排序。"""
        text,_ = brain.clean_line(text)
        m=re.match(r"^(?:选|拿|点|首推|推荐)"+SPOT_WORD+r"?的?，?[「【“\s]*",text)
        if not m:return ""
        known=job.get("ocr") or data.augments
        name=max((n for n in known if n and text.startswith(n,m.end())),key=len,default="")
        if not name:return ""
        rest=text[m.end()+len(name):]
        return "" if any(len(n)>=2 and n in rest for n in (job.get("ocr") or [])) else name

    def reply(self, jid: str, raw: str, partial: bool) -> str:
        job = self.alive(jid)
        if not job:
            log.log("回复", f"丢掉一条旧回复（{self.old.get(jid, '编号不认识')}）", "WARN", job=jid)
            return "stale"
        obj, note = brain.parse_reply(raw, jid)
        if obj is None or obj.get("id")!=jid:
            note=note or "缺少匹配的提问编号"
            log.log("回复", note, "WARN", job=jid)
            log.close_job(jid, "没用上", note)
            self._score(job, 0, False)
            reason=f"这次回复没用上：{note}"
            if job["trigger"] in ("ask","augment"):
                job["card_error"]=reason
                key_finish(job,reason,False)
            coach.banner(reason,"warn")
            return "bad"
        if not self.alive(jid):return "stale"
        if job["trigger"]=="augment":
            # OCR 与模型并跑。在本机仍在比对时，不让过早返回的推荐跳过核对。
            gate=job.get("ocr_wait")
            if gate and not gate.is_set():
                gate.wait(max(0.,min(2.6,job.get("ocr_until",0)-time.monotonic())))
                if not self.alive(jid):return "stale"
            with self.say_lock:job.pop("held",None)
            rows=brain.normalize(obj,data,cfg["keys"]).get("ranking",[])
            firsts=[i for i,row in enumerate(rows) if row["grade"]=="首选"]
            if len(rows) in SPOTS and len(firsts)==1 and firsts[0]!=0:
                rows.insert(0,rows.pop(firsts[0]))
                obj["ranking"]=rows
            names=[row["name"] for row in rows]
            seen=job.get("ocr") or []
            reason=""
            if len(names) not in SPOTS or len(set(names))!=len(names) or not all(names):
                reason="AI 没读全牌面。等牌面稳定后再点「比强化」"
            elif len(firsts)>1 or rows[0]["grade"] in ("别选","不选","不推荐","不建议","放弃","重摇"):
                reason="AI 给出的首选与排序冲突，已暂停播报，请重新比强化"
            elif seen and set(names)!=set(seen):
                reason="AI 与本机读到的牌不一致，请核对后再点「比强化」"
            if reason:
                job["card_error"]=reason
                coach.banner(reason,"warn")
                key_finish(job,reason,False)
                log.close_job(jid,"没用上",reason)
                return "bad"
            first=names[0]
            pos=SPOTS[len(seen)][seen.index(first)] if len(seen) in SPOTS else ""
            log.job(jid, "decision", pick_at=time.monotonic(),
                    pick=(seen.index(first)+1, len(seen)) if pos else None)
            spoken, tone = brain.clean_line(obj.get("voice"))
            # 首选核对用正文，方向统一由 _voice 按本机顺序校准。标签不参与匹配。
            if self.first_pick({"ocr": names}, spoken) != first or any(n in spoken for n in names[1:]):
                spoken = "选" + (pos+"的" if pos else "") + first
                why = rows[0].get("why", "")
                if why and not any(n in why for n in names[1:]):
                    spoken += "，" + why[:36]
            if job.get("early_pick") and job["early_pick"]!=first and jid in self.voiced:
                self.voiced.pop(jid)
                spoken="更正，"+spoken
                log.log("强化",f"先说了 {job['early_pick']}，完整排序是 {first}，已更正","WARN",job=jid)
            obj["voice"] = (f"[{tone}] " if tone else "") + spoken
        if job["trigger"]!="augment":
            # 非比牌回答不能覆盖最新一轮三选一，或消耗本局待选次数。
            obj.pop("ranking",None)
            obj.pop("reroll",None)
        if job["trigger"]=="ask":
            answer=brain.normalize(obj,data,cfg["keys"])
            if not any(answer.get(k) for k in ("voice","now","why","choices","buy_next","ranking","lesson","threats","skill_prio","buy_why","drill")):
                msg="这次没有收到具体建议，请再按 F6"
                job["card_error"]=msg
                coach.banner(msg,"warn")
                key_finish(job,msg,False)
                log.close_job(jid,"没用上",msg)
                return "bad"
            if not answer.get("now") and answer.get("voice"):
                obj["now"]=brain.clean_line(answer["voice"])[0]
        job["verified"]=True
        log.job(jid, "reply")
        if job["trigger"]=="test":
            if obj.get("voice")!="教练已就绪":
                coach.banner("测试回复格式不符合预期，请重试","warn")
                log.close_job(jid,"没用上","未正确回复测试句")
                return "bad"
            coach.banner("连接测试通过 · "+self.who())
            log.close_job(jid,"完成")
            return "ok"
        if str(obj.get("voice") or "").strip():
            self.voice(jid, str(obj["voice"]))
        else:
            log.say("", TRIGGER_CN[job["trigger"]], False, "教练判断现在不用说", job=jid)
        with lock:
            if not self.alive(jid):return "stale"
            coach.take_reply(job, obj)
            job["answered"]=True
        log.close_job(jid, "完成", note or ("网页提前停了，用了已写完的部分" if partial else ""))
        self.error = ""
        return "ok"

    def report(self, jid: str, status: str, detail: str) -> None:
        with self.lock:
            cur = self.cur and self.cur["id"] == jid
            if not cur:return
            active_job=self.cur
            who = {"gpt":"GPT","claude":"Claude","gemini":"Gemini","match":"局内专用对话"}[self.cur["by"]]
            if self.cur.get("void"):
                if status in ("done","idle","error"):self.cur=None
                return
            if status in ("done", "error", "idle") and cur:
                self.cur = None
        if status == "sent":
            log.job(jid, "injected")
        elif status == "error":
            self.error = detail[:160]
            log.log("插件" if who == "Gemini" else who, f"{'发送' if who == 'Gemini' else '回答'}失败：{detail}", "ERROR", job=jid)
            log.close_job(jid, "失败", detail[:200])
            msg=f"发给 {who} 失败：{detail[:60]}"
            key_finish(active_job,msg,False)
            coach.banner(msg,"bad")
        elif status in ("done","idle") and not active_job.get("answered") and not active_job.get("card_error"):
            msg=detail[:100] or who+" 没有返回可用的回答，请重试"
            if active_job["trigger"] in ("ask","augment"):
                key_finish(active_job,msg,False)
                if active_job["id"]==self.last_manual:coach.banner(msg,"warn")
            log.close_job(jid, "没用上",msg)

    def snapshot(self) -> Dict[str, Any]:
        with self.lock:
            self._tidy(time.monotonic())
            on = self.connected()
            return {"connected": on, "ver": self.ext["ver"], "tab_ready": on and self.ext["ready"], "title": "",
                    "busy": bool(self.cur or self.pending) or (self.by()=="gemini" and on and self.ext["busy"]), "pending":len(self.pending), "asking": TRIGGER_CN.get(self.cur["trigger"], "") if self.cur else "",
                    "sent": self.sent, "error": self.error, "slow": self.slow and self.by() == "gemini", "health": self.ext["health"] if on else {},
                    "who": self.who(), "ready": self.ready(), "claude": claude.snapshot(), "gpt":gpt.snapshot()}


# ================================================================ 教练
EMPTY_CARD: Dict[str, Any] = {"now": "", "why": "", "lesson": "", "choices": [], "buy_next": [], "buy_why": "", "skill_prio": [], "threats": [], "drill": "", "ranking": [], "reroll": "", "not_best": "", "aug_plan": {}, "at": "", "from": "", "ranking_at": 0.0}


class Coach:
    def __init__(self) -> None:
        self.state: Optional[Dict[str, Any]] = None
        self.tr = brain.Tracker()
        self.session = MatchSession()
        self.prompts = brain.PromptMaker(data)
        self.picker = brain.VariantPicker(read_json(SPEED_PATH, {}))
        self.phr = brain.Phrases()
        self.watch = watch.Watcher(data)
        self.practice = match_focus.Planner(data)
        self.card: Dict[str, Any] = json.loads(json.dumps(EMPTY_CARD))
        self.recap: Dict[str, Any] = {}
        self.game_mark = time.strftime("%Y%m%d-%H%M%S")
        self.note = {"text": "等待进入对局", "level": "ok", "at": ""}
        self.miss = 0
        self.playing = False
        self.over = ""
        self.book: Dict[str, List[Dict[str, Any]]] = read_json(LESSONS_PATH, {})
        self.last_auto = 0.0
        self.opening_until=0.0
        self.opening_id=""
        self.aug_wait: List[int] = []
        self.aug_book: List[Dict[str, Any]] = []  # 这局每次三选一：看到哪三张、拿了哪张
        self.death_told = True  # 这次阵亡讲过没有
        self.last_key = {}
        self.prompt_lock = threading.RLock()
        self.lcu: Dict[str, Any] = {"online": False, "phase": "", "pick": "", "bench": [], "error": "", "at": ""}
        self.cred: Any = None
        self.reading = False
        self.mastery: Dict[str, Dict[str, int]] = {}
        self.live_url = LIVE_URL
        self.said_local = ""
        self.feed: List[Dict[str, Any]] = []

    # ---- 小工具
    def banner(self, text: str, level: str = "ok") -> None:
        self.note = {"text": text, "level": level, "at": time.strftime("%H:%M:%S")}

    def event(self, text: str, kind: str = "") -> None:
        clock = self.state["clock"] if self.state else time.strftime("%H:%M")
        self.feed.insert(0, {"clock": clock, "text": text, "kind": kind})
        del self.feed[30:]

    def fighting(self) -> bool:
        s = self.state
        return bool(s and self.playing and self.tr.in_fight(s["t"]))

    def lessons(self, cid: str) -> List[Dict[str, Any]]:
        return [r for r in self.book.get(cid,[]) if not r.get("fragment")][-6:]

    def familiar(self, cid: str) -> bool:
        k = (cfg.get("know") or {}).get(cid)
        if k is not None:
            return bool(k)
        m = self.mastery.get(cid)
        if m:
            return m["points"] >= 20000 or m["level"] >= 7
        return len(self.lessons(cid)) >= 5

    def key(self, cid: str) -> int:
        return (data.champs.get(cid) or {}).get("k", 0)

    def prio_skills(self) -> List[str]:
        if self.card["skill_prio"]:
            return self.card["skill_prio"]
        g = data.guides.get(self.state["me"]["id"] if self.state else "")
        return g["order"] if g else ["Q", "W", "E"]

    def wanted(self) -> List[str]:
        if not self.state:
            return []
        defaults = brain.default_build(data, self.state, [b["items"] for b in ref.champ(self.key(self.state["me"]["id"])).get("builds") or []])
        no = deep.skipped()  # 深度分析说这局先别出的，不再拿来凑后面的位置
        first = deep.wants()[0]  # 深度分析看得最全，出装顺序以它为准；说话那一路和统计只往后补
        rest = [x for x in list(self.card["buy_next"]) + defaults if x not in no] if first else list(self.card["buy_next"]) + [x for x in defaults if x not in no]
        return brain.pending_items(data, self.state, list(dict.fromkeys(first + rest)))

    def current_advice(self, card, s):
        """模型回复可能晚于购买。按此刻背包再次核对，不更改对局外的历史记录。"""
        if not s:
            return card
        if "buy_next" in card:
            card["buy_next"] = brain.pending_items(data, s, card["buy_next"])
        for field in ("now","why","lesson","buy_why","drill"):
            if card.get(field) and brain.obsolete_purchase(data, s, card[field]):
                card[field] = ""
        if card.get("choices"):
            card["choices"] = [x for x in card["choices"] if not any(
                brain.obsolete_purchase(data,s,x.get(k)) for k in ("do","when"))]
        return card

    def refs(self, trigger: str, s: Dict[str, Any]) -> List[str]:
        """从本机的大量数据里，只挑和这局、这次提问有关的几行给 AI，免得拖慢回复。"""
        if trigger in ("patrol", "test"):
            return []
        me, foes, out = s["me"]["id"], [p["id"] for p in s["enemies"]], []
        out += ref.compare([p["id"] for p in s["allies"]], foes, data)
        if trigger == "augment":
            return out
        mod = [f"{p['champ']}{'（玩家）' if p['is_me'] else ''}：{t}" for p in s["allies"][:5] + s["enemies"] if (p["is_me"] or p in s["enemies"]) for t in [ref.mod_text(p["id"], s["mode"])] if t]
        if mod and trigger == "opening":
            out.append("这个模式的平衡修正：" + "；".join(mod))
        if s["aram"]:
            b = ref.pack(me, data, s["mode"])["builds"]
            if b and trigger in ("opening", "death", "ask"):
                remaining = []
                for x in sorted(b, key=lambda x: -x["n"])[:2]:
                    names = brain.pending_items(data, s, x["names"])
                    if names:remaining.append(f"{'、'.join(names)}（原组合{x['n']}局）")
                if remaining:
                    out.append("常见三件套中尚未完成的装备：" + "；".join(remaining))
        if trigger == "opening":
            out += [f"对付{p['champ']}（官方提示）：{(data.champs[p['id']].get('foe') or [''])[0][:60]}" for p in s["enemies"] if (data.champs.get(p["id"]) or {}).get("foe")][:5]
        return out

    def extra(self, cid: str, mode: str = "KIWI") -> Dict[str, Any]:
        """一个英雄的全部参考数据，加上玩家自己的战绩。"""
        return {"ref": ref.pack(cid, data, mode), "mine": {}, "familiar": self.familiar(cid), "mastery": self.mastery.get(cid),
                "lessons": [x for x in self.lessons(cid) if x.get("lesson")][-3:]}

    def aug_took(self) -> List[str]:
        return [x["took"] for x in self.aug_book if x.get("sure") is True and x.get("took")]

    def aug_plan(self, s: Dict[str, Any]) -> Dict[str, Any]:
        """整局都看得到的“追什么强化”。根据当前局面显示候选，与已确认的选择分开。"""
        if s["mode"] != "KIWI":
            return {}
        ai = self.card["aug_plan"] or {}
        short = sum(1 for d in self.tr.deaths if d["alive"] <= 60)
        p = ref.plan(self.key(s["me"]["id"]), s["me"]["level"], brain.team_read(data, s["enemies"]), ref.shape([x["id"] for x in s["enemies"]], data), short, ai.get("want") or [], self.aug_took())
        return {**p, "dir": ai.get("dir", ""), "why": ai.get("why", ""), "avoid": ai.get("avoid", ""), "wait": self.aug_wait, "book": self.aug_book}

    def deep_game(self, me: Dict[str, Any]) -> Dict[str, Any]:
        """历史记录里用来分局的标记。同一局的每次分析和赛后复盘用同一个编号。"""
        return {"game": self.game_mark, "champ": me["champ"], "cid": me["id"]}

    def deep_context(self, why: str) -> Optional[Dict[str, Any]]:
        """深度分析要的资料。不赶时间，所以给得比说话那一路全。不含玩家名字，也不发截图。"""
        with lock:
            keys, s = dict(cfg["keys"]), self.state
            if why == "recap":
                rep = self.recap.get("facts")
                return {"keys": keys, "game": self.deep_game(rep), "report": rep, "clock": rep["clock"], "augs": self.aug_took(), "lessons": [x["lesson"] for x in self.lessons(rep["id"]) if x.get("lesson")], "before": deep.brief()} if rep else None
            if not self.playing or not s or self.miss >= 8:
                return None
            cid = s["me"]["id"]
            g = data.guides.get(cid) or {}
            guide = "；".join(f"{n}：{brain.key_text(g[k], keys)}" for k, n in (("core", "核心"), ("fight", "团战"), ("safe", "保命"), ("wrong", "易错")) if g.get(k))
            card = self.current_advice(dict(self.card), s)
            surface = "；".join(x for x in (card["now"], "出装 " + "、".join(card["buy_next"]) if card["buy_next"] else "") if x)
            return {"keys": keys, "game": self.deep_game(s["me"]), "state": s, "tr": self.tr, "shop": brain.shopping(data, s, self.wanted()), "clock": s["clock"], "guide": guide, "surface": surface,
                    "refs": self.refs("opening", s), "aug": self.aug_text(s), "augs": self.aug_took(), "lessons": [x["lesson"] for x in self.lessons(cid) if x.get("lesson")], "foes": self.watch.brief()}

    def deep_items(self, sec: Dict[str, Any]) -> None:
        """深度分析定好的出装顺序，直接换到副屏的出装清单上，价格照旧由本机算。"""
        with lock:
            if self.playing and self.state:
                names = brain.pending_items(data, self.state, [x["name"] for x in sec["next"]])
                if names:
                    self.card.update(buy_next=names[:5], buy_why="")

    def aug_text(self, s: Dict[str, Any], cards: Any = None) -> str:
        """cards 是按 F7 时本机读到的牌名，空列表表示没读出来。别的提问不传，只给方向。"""
        key = self.key(s["me"]["id"])
        L = [ref.aug_hint(key) if cards is None else ref.cards_text(key, cards, card_reader.PLACES[len(cards)]) if cards else ref.tiers_text(key)]
        for x in self.aug_book:
            if x.get("sure") is True and x.get("took"):
                L.append(f"{x['clock']} 已确认拿了：{x['took']}（{ref.aug(x['took']).get('d', '')[:50]}）")
            elif x.get("sure") is not True:
                L.append(f"{x['clock']} 选择未确认，不能当作已获得。")
        return "\n".join(x for x in L if x)

    def off_data(self, r: Dict[str, Any]) -> str:
        """AI 的首选不是数据最好的那张时，把原因摆出来；它没说原因也照实写。"""
        names = [x["name"] for x in r["ranking"]]
        best = ref.best_cards(self.key(self.state["me"]["id"]), names)
        if not best or names[0] in best:
            return ""
        return f"数据最好的是{'、'.join(best)}。" + ("教练改选的理由：" + r["not_best"] if r.get("not_best") else "教练没说清为什么不选它，拿不准就选数据最好的。")

    def aug_seen(self, ranking: List[Dict[str, Any]], s: Dict[str, Any]) -> None:
        """候选牌保留推荐顺序，只有玩家确认后才计入已选。同一次里重摇过的，只留最后看到的三张；一次阵亡攒了两次可选时，三张全变就算下一次。"""
        cards = [{"name": x["name"], "grade": x["grade"], "rar": x.get("rar", "")} for x in ranking[:4]]
        old = self.aug_book[-1] if self.aug_book else None
        same = bool(old) and bool({c["name"] for c in old["cards"]} & {c["name"] for c in cards})
        if old and old["open"] and s["t"] - old["t"] < 150 and (same or not self.aug_wait):
            if not old.get("sure"):
                old.update(cards=cards, took="", sure=False, revision=uuid.uuid4().hex)
            else:
                return
        else:
            self.aug_book.append({"t": s["t"], "clock": s["clock"], "cards": cards, "revision": uuid.uuid4().hex, "took": "", "sure": False, "open": True})
            self.aug_wait = self.aug_wait[1:]

    # ---- 每秒读一次局面
    def live_loop(self) -> None:
        while not stop.is_set():
            t0 = time.monotonic()
            try:
                raw = None
                try:
                    raw, verified = public_live.fetch(self.live_url, timeout=.8)
                    if not verified:
                        raw=None
                        self.lcu.update(error="无法核实游戏证书，已停止读取。")
                except (public_live.NoGame, ValueError, OSError):
                    pass
                self.tick(raw)
            except Exception as e:
                log.error("对局", "处理局面", e)
            stop.wait(max(0.1, 1.0 - (time.monotonic() - t0)))

    def tick(self, raw: Optional[Dict[str, Any]]) -> None:
        if not raw or not raw.get("allPlayers"):
            self.miss += 1
            self.session.backward = None
            if not self.playing or self.miss < 8:
                return
            with lock:
                phase = self.lcu.get("phase")
                if self.lcu.get("online") and phase in MATCH_END + MATCH_RESTRICTED:
                    self.over = self.tr.sig
                    self.finish()
                elif self.miss == 8:
                    self.banner("对局数据暂时中断，保留本局，等待重连","warn")
                    log.log("对局","暂时读不到对局数据，保留本局，等待重连","WARN")
                elif self.miss >= 45 and not self.lcu.get("online"):
                    # 客户端和对局接口同时离线，不把这段无胜负的进度写成赛后记录。
                    self.playing, self.state = False, None
                    bridge.clear("对局数据中断")
                    voice.hush()
                    self.banner("两个接口都已离线，恢复后继续本局","warn")
            return
        s = brain.parse_live(raw, data)
        if s["mode"] in {"TFT", "UNKNOWN"} or not any(p["is_me"] for p in s["allies"]):
            return
        with lock:
            token = self.session.accept(raw.get("gameData") or {}, closed=bool(self.over))
            if token is None:
                return
            corrected = self.session.stable_players(raw, data)
            if corrected is not raw:
                s = brain.parse_live(corrected, data)
                if self.session.changed == 1:
                    log.log("对局","识别到英雄临时变身，继续本局并保留战绩与提问")
            s["sig"] = token
            fresh = self.tr.begins_match(s)
            if self.miss >= 8 and not fresh:
                self.banner("对局数据已恢复，继续本局")
            self.miss = 0
            if self.playing and fresh:
                self.finish(quiet=True)
            if not self.playing and not fresh:  # 断线重连，接着教
                self.playing = True
                lounge.stop()
                if not log.match:
                    log.start_match(s["me"]["champ"], s["mode_cn"] + "，重连")
            if fresh:
                self.card = json.loads(json.dumps(EMPTY_CARD))
            self.state = s

            moments = self.tr.feed(s, data, self.wanted(), self.prio_skills())
            for m in moments:
                self.on_moment(m, s)
            self.look_out(s)
        if s["t"] > 90 and self.aug_wait and self.aug_wait[0] <= 3:
            self.aug_wait = [x for x in self.aug_wait if x > 3]
        self.auto(s)
        if cfg.get("match_link"):game_room.events(s)

    def comparing(self,s):
        return bool(s.get("mode")=="KIWI" and self.card.get("ranking")
                    and time.time()-self.card.get("ranking_at",0)<30)

    def update_focus(self,s):
        plan=self.practice
        if plan.match!=s.get("sig") or s["t"]<plan.last_t-5:plan.reset(s.get("sig"))
        lanes={}
        return plan.update(s,cfg.get("hard_skills",{}),plan.form,lanes,cfg.get("keys",{}))

    def look_out(self, s: Dict[str, Any]) -> None:
        """对手变强、该盯的人变了、复活出门：本机规则当场提醒，不等 AI。"""
        if not self.playing:
            return
        st, w = s["stats"], self.watch
        returning=bool(w.dead and not s["me"]["dead"] and s["t"]>100)
        w.feed(s, self.tr, "ap" if st["ap"] > st["ad"] else "ad", s["me"]["id"] in brain.HEALERS)
        board=self.update_focus(s)
        # Personal flags win over the general damage score. Never override duplicate champion checks.
        priority={r["id"]:r for r in board.get("risks",[]) if not r["dead"]}
        w.cues.order.sort(key=lambda row:-priority.get(row["id"],{}).get("rank",0))
        if returning and self.tr.deaths:
            death=self.tr.deaths[-1]
            killer=(death.get("by") or [""])[0]
            row=next((p for p in s["enemies"] if p["champ"]==killer),None)
            flagged=priority.get(row["id"]) if row else None
            if (flagged and flagged["marked"] and 0<=s["t"]-death["t"]<=100
                    and cfg.get("enemy_alerts",True) and cfg.get("voice_enabled",True)):
                self.practice.drill=(flagged["id"],flagged["slot"],s["t"],"出门留意")
                w.waiting=[x for x in w.waiting if x["kind"]!="back"]
        # 老提醒的六级事件由新队列统一处理，避免重复念，同一局最多保留一次开场说明。
        w.waiting=[item for item in w.waiting if item["kind"]!="six"]
        if not cfg.get("enemy_alerts",True) or not cfg.get("voice_enabled",True):
            w.waiting.clear()
            w.cues.pending.clear()
            self.practice.pending=self.practice.drill=None
        if not cfg.get("voice_enabled",True) or not voice.free() or time.monotonic()<self.opening_until:
            return
        t=s["t"]
        # 主动提问优先。F7 比较未返回时不给用户插入长句。
        if any(j.get("trigger") in ("ask","augment") and not j.get("void") and not j.get("answered") for j in [bridge.cur or {},*list(bridge.pending)]):
            return
        if self.comparing(s):return
        if cfg.get("enemy_alerts", True) and s["me"].get("id"):
            # One short notice for simultaneous level-ups. Retain all detail in the sidebar.
            for cid,evt in list(w.cues.pending.items()):
                if evt["kind"]=="six" and (evt["at"]-self.practice.six_notice<7 or t-evt["at"]>7):
                    w.cues.pending.pop(cid,None)
            cue=w.cues.choose(w,t,cfg.get("freq","标准"),s["me"]["dead"])
            immediate=self.practice.danger_line(s)
            if immediate and cue and cue["kind"]=="six" and cue["id"]==immediate["id"]:cue=immediate
            # Lead with a partner when available. Do not displace a newly learned threat or a fed enemy.
            if cue and cue["kind"]=="intro" and cfg.get("team_intro") and board.get("partner") and not self.fighting() and t<=70:
                threat=next((p for p in s["enemies"] if p["id"]==cue["id"]),{})
                if (threat.get("k",0)-threat.get("d",0)<3
                        and ("partner" not in self.practice.seen or t-self.practice.last<7)):cue=None
            if cue:
                if cue["kind"]=="six":
                    target=next(p for p in s["enemies"] if p["id"]==cue["id"])
                    cue["text"]=match_focus.level_notice(data,target)
                if cue["kind"]=="intro":
                    risk=next((r for r in board["risks"] if not r["dead"] and r["id"]==cue["id"]),None)
                    if risk and (risk["marked"] or risk["specific"]):
                        names=watch.spoken_spells(watch.spell_pair(next(p for p in s["enemies"] if p["id"]==cue["id"])))
                        cue["text"]=cue["champ"]+"带"+"和".join(names)+"，"+("留意六级后" if risk["slot"]=="R" and risk["level"]<6 else "防")+risk["skill"]+"，"+risk["short"]+"。"
                if voice.say(cue["text"],2,"敌方技能",topic="enemy",mood=voice_moods.enemy_tone(cue["kind"],cue["text"]) if voice_moods else "",limit=62,
                             match_epoch=bridge.epoch,until=time.monotonic()+7,
                             cue_guard=dict(id=cue["id"],session=self.practice.token)):
                    self.event(cue["text"],"enemy")
                    w.log=(w.log+[cue["text"]])[-5:]
                    if cue["kind"]=="six":
                        self.practice.six_notice=t
                        w.cues.pending={k:v for k,v in w.cues.pending.items() if v["kind"]!="six"}
                        w.told[cue["id"]+"|ult"]=t
                        self.practice.pending=None
                    drill=self.practice.drill
                    if drill and cue["id"]==drill[0] and cue["kind"]=="intro" and risk and risk["slot"]==drill[1]:
                        self.practice.drill=None
                        self.practice.last_drill[cue["id"],risk["slot"]]=t
                    w.last_said=t
                    w.cues.acknowledge(cue,t)
                return
            if t-w.last_said>=7:
                drill=self.practice.drill_line(s,self.fighting())
                if drill:
                    if voice.say(drill["text"],2,"敌方技能",topic="enemy",again=False,
                            match_epoch=bridge.epoch,until=time.monotonic()+6,
                            cue_guard=dict(id=drill["id"],slot=drill["slot"],session=self.practice.token)):
                        self.practice.last_drill[drill["id"],drill["slot"]]=t
                        self.practice.drill=None
                        w.last_said=t
                        self.event(drill["text"],"enemy")
                    return
        if cfg.get("team_intro",True) and t-w.last_said>=6:
            item=self.practice.line(s,self.fighting(),cfg.get("freq","标准"))
            if item:
                if voice.say(item["text"],2,"阵容配合",topic="team",limit=62,again=False,
                             match_epoch=bridge.epoch,until=time.monotonic()+7,
                             cue_guard=dict(id=item["id"],session=self.practice.token,form=item["form"],
                                            side="enemies" if item["key"]=="enemy_up" else "allies")):
                    self.practice.ack(item,t)
                    w.last_said=t
                return
        if not cfg.get("enemy_alerts",True):return
        a = w.next(t, cfg.get("freq", "标准"), s["me"]["dead"])
        if not a:return
        text = a["text"]
        if a["kind"]=="ahead":
            target=next((p for p in s["enemies"] if p["id"]==a["id"]),None)
            if not target or t-self.practice.six_notice<12:return
            text=match_focus.level_notice(data,target,int(a["what"]))
        if voice.say(text, 2, "盯对手", topic="enemy", mood=voice_moods.enemy_tone(a["kind"],text) if voice_moods else "", limit=70,
                     match_epoch=bridge.epoch,until=time.monotonic()+7,cue_guard=dict(id=a["id"],session=self.practice.token,watch={k:a[k] for k in ("kind","id","what")})):
            self.event(a["text"], "enemy")
            w.said(a, s["t"])
        else:
            w.waiting.remove(a)

    def state_text(self, s: Dict[str, Any]) -> str:
        return f"时间: {time.strftime('%Y-%m-%d %H:%M:%S')}\n" + brain.facts(s, self.tr, data, cfg["keys"], brain.shopping(data, s, self.wanted())) + "\n"

    def on_moment(self, m: Dict[str, Any], s: Dict[str, Any]) -> None:
        k, me, char = m["kind"], s["me"], cfg.get("char_id", "gemini")
        key = lambda slot: cfg["keys"].get(slot, slot)
        if k == "start":
            bridge.clear("新一局开始")
            voice.hush()
            voice.gate=brain.SpeechGate()
            if voice.cache:voice.cache.clear()
            self.prompts=brain.PromptMaker(data)
            self.playing, self.over = True, ""
            self.receipt=usage_book.start("game",self.session.game)
            lounge.stop()
            self.card = json.loads(json.dumps(EMPTY_CARD))
            self.recap, self.feed, self.aug_wait, self.aug_book = {}, [], [], []
            self.game_mark = time.strftime("%Y%m%d-%H%M%S")
            deep.begin()
            self.watch.reset()
            self.practice.reset(s.get("sig"))
            self.last_auto = time.monotonic()
            log.start_match(me["champ"], s["mode_cn"])
            self.banner(f"新的一局：{me['champ']}")
            self.start_opening(s)
        elif k == "death":
            d = self.tr.deaths[-1]
            by = "、".join(d["by"][:3]) or "未知"
            self.event(f"阵亡，被{by}击杀" + (f"等{len(d['by'])}人" if len(d["by"]) > 3 else ""), "death")
            log.log("对局", f"阵亡：{d['clock']} 被{by}击杀，身上{d['gold']}金，这条命{d['alive']:.0f}秒")
            shop = brain.shopping(data, s, self.wanted())
            self.said_local = ""
            if shop["buy_now"] and s["aram"]:
                line = self.phr.get("death_buy", char, item=shop["buy_now"][0])
                if voice.say(line, 2, "本地", topic="gold"):
                    self.said_local = line
            self.death_told = False

            self.death_soon(6.0 if self.aug_wait else 0.4)  # 有强化可选时先等 F7，免得两个提问互相打断
        elif k == "respawn":
            bridge.expire_choice()
            self.aug_wait = []
            # 手动读取的牌面按本轮点击和有效期处理，复活不等于选牌完成。
            if time.time()-self.card.get("ranking_at",0)>12:
                self.card.update(ranking=[],reroll="",ranking_at=0.)
            if self.aug_book:
                self.aug_book[-1]["open"] = False
        elif k == "augment" and m["level"] <= 3 and s["t"] > 90:
            pass  # 开局那次在泉水里已经选过
        elif k == "augment":
            self.aug_wait.append(m["level"])
            self.event(f"{m['level']} 级强化可以选了", "augment")
            if m["level"] > 3 and not me["dead"]:
                way = re.split(r"[，。、；,]", (self.card["aug_plan"].get("dir") or "").strip("。，"))[0]
                line = self.phr.get("augment_dir", char, level=m["level"], dir=way) if way and len(way) <= 12 else self.phr.get("augment", char, level=m["level"])
                voice.say(line, 2, "本地", topic="augment")
        elif k == "skill_point":
            voice.say(self.phr.get("skill_point", char, key=key(m["slot"])), 2, "本地", topic="skill")
        elif k == "can_buy" and s["aram"]:
            voice.say(self.phr.get("can_buy", char, item=m["item"]), 1, "本地", topic="gold")
        elif k == "objective":
            voice.say(self.phr.get("objective", char, name=m["name"]), 2, "本地")
        elif k == "enemy_item":
            it = data.items.get(m["id"]) or {}
            self.event(f"对面{m['champ']}做出{m['item']}：{it.get('p') or it.get('d', '')[:40]}", "enemy")

        elif k == "bought":
            it = data.items.get(next((i["id"] for i in me["items"] if i["n"] == m["item"]), "")) or {}
            if it.get("t", 0) >= 2000:
                self.event(f"你做出了{m['item']}", "buy")

        elif k == "end":
            self.over = s["sig"]
            self.finish()

    def start_opening(self,s):
        self.opening_until=0.
        self.opening_id=""
        if cfg.get("match_link"):
            if cfg.get("bridge_enabled",True):game_room.opening(s)
            return
        if s["t"]>=600 or not cfg.get("auto_enabled",True) or not bridge.ready():
            self.open_line(s)
            if s["t"]<600 and cfg.get("auto_enabled",True) and cfg.get("bridge_enabled",True):
                self.ask("opening")
            return
        # 给实时战术留一个短窗口。旧版的第二句会撞上本地开场白的四秒间隔。
        start=time.monotonic()
        epoch=bridge.epoch
        result=self.ask("opening")
        if not result.get("ok"):
            self.open_line(s)
            return
        jid=result["id"]
        self.opening_id=jid
        self.opening_until=start+5.2 if jid not in bridge.voiced else 0.
        if self.opening_until:
            timer=threading.Timer(max(.05,self.opening_until-time.monotonic()),
                self.opening_fallback,args=(jid,epoch,start,voice.mute_epoch))
            timer.daemon=True
            timer.start()

    def opening_fallback(self,jid,epoch,start,mute):
        with lock:
            if self.opening_id!=jid:return
            self.opening_until=0.
            if (not self.playing or not self.state or stop.is_set() or self.state["me"]["dead"]
                    or bridge.epoch!=epoch or bridge.last_manual_at>start or voice.mute_epoch!=mute
                    or jid in bridge.voiced or voice.queue or voice.cur or voice.gate.last_end>=start):
                return
            self.open_line(self.state)

    def open_line(self, s: Dict[str, Any]) -> None:
        cid, champ = s["me"]["id"], s["me"]["champ"]
        g = brain.guide_view(data, cid, cfg["keys"])
        old = self.lessons(cid)
        if old and old[-1].get("lesson"):
            voice.say(f"{champ}，上次记下的：{old[-1]['lesson']}", 2, "本地")
        elif g and not self.familiar(cid):
            voice.say(f"{champ}：{g['core']}", 2, "本地", limit=70)
        else:
            voice.say(f"{champ}，开局先看副屏的出装和加点。", 2, "本地")

    def finish(self, quiet: bool = False) -> None:
        if not self.playing:
            return
        self.playing = False
        self.opening_id=""
        self.opening_until=0.
        bridge.clear("对局已结束")
        if cfg.get("match_link"):game_room.reset()
        deep.clear("对局已结束")
        if voice.cache:voice.cache.clear()
        voice.hush()
        with lock:
            rep = self.tr.report()
        if not rep or rep["minutes"] < 1 or (quiet and not rep["result"]):
            # 中途退出、切换版本或发现新一局，并不证明上一局已经结算。
            log.end_match({})
            self.state = None
            return
        try:
            log.end_match(rep)
            self.recap = {"facts": rep, "at": time.strftime("%H:%M")}
            self.archive(rep)
        except Exception as e:
            log.error("复盘", "整理本局", e)
        claude.end_game()
        if not quiet and rep["minutes"] >= 4 and not cfg.get("match_link") and cfg.get("bridge_enabled", True) and cfg.get("auto_enabled",True):
            self.ask("recap")
            self.banner("本局已结束，正在复盘")
        else:
            self.banner("本局记录已保存")
        self.state = None

    def archive(self, rep: Dict[str, Any]) -> None:
        """和旧教练一样把整局记录留给长期记忆用。"""
        items = read_json(base.PENDING_MATCHES_PATH, [])
        items = items if isinstance(items, list) else []
        en = "\n".join(f"  - {e['champ']} {e['kda']} 装备:[{', '.join(e['items'])}]" for e in rep["enemies"])
        items.append({"date": time.strftime("%Y-%m-%d %H:%M"), "champion": rep["champ"], "reason": "对局结束自动记录",
                      "final_state": f"模式:{rep['mode']} | 时间:{rep['clock']} | 比分:{rep['score']} | {rep['result']}\n我方英雄:{rep['champ']} {rep['kda']} | 剩余金币:{rep['gold_left']}\n装备:{', '.join(rep['items'])}\n【敌方】\n{en}"})
        write_json(base.PENDING_MATCHES_PATH, items[-20:])
        # 对局明细始终留在此安装的本地目录。
        s = self.book
        s.setdefault(rep["id"] or rep["champ"], []).append({"date": time.strftime("%Y-%m-%d %H:%M"), "mode": rep["mode_cn"], "kda": rep["kda"], "result": rep["result"], "clock": rep["clock"], "items": rep["items"]})
        s[rep["id"] or rep["champ"]] = s[rep["id"] or rep["champ"]][-20:]
        write_json(LESSONS_PATH, s)
        # 复盘只保存在本机。

    # ---- 什么时候主动问
    def auto(self, s: Dict[str, Any]) -> None:
        if cfg.get("match_link"):return
        if not self.playing or not cfg.get("auto_enabled", True) or not bridge.ready() or s["me"]["dead"]:
            return
        if bridge.by() == "claude" and claude.save_mode():
            return  # 会员额度快用完了，留给按键提问
        if time.monotonic() - self.last_auto >= PATROL_GAP.get(cfg.get("freq"), 60) and not bridge.cur and not bridge.pending:
            self.ask("patrol")

    def death_soon(self, wait: float) -> None:
        if cfg.get("match_link"):return
        t = threading.Timer(wait, self.death_ask, args=(len(self.tr.deaths),))
        t.daemon = True
        t.start()

    def death_ask(self, n: int) -> None:
        """讲这次阵亡。已经讲过、换了一条命、快复活，或者正在问别的，就不问。"""
        s = self.state
        if self.death_told or n != len(self.tr.deaths) or not s or not s["me"]["dead"]:
            return
        if any(j and not j.get("void") and j["trigger"] in ("augment", "ask", "death") for j in [bridge.cur, *bridge.pending]):
            return  # 选强化答完会再来一次
        if self.tr.deaths and s["t"] - self.tr.deaths[-1]["t"] > 3 and s["me"]["dead"] < 6:
            return
        self.ask("death")

    def ask(self, trigger: str, pressed=None, frame=None) -> Dict[str, Any]:
        try:
            manual=trigger in ("ask","augment")
            fresh_press=pressed is None
            if fresh_press:pressed=time.monotonic()
            epoch=bridge.epoch
            if manual and self.playing and self.state and cfg.get("bridge_enabled",True):
                if (fresh_press or pressed!=bridge.last_manual_at) and not bridge.replace_manual(pressed):return {"ok":False,"message":"已换到新的提问"}
            with self.prompt_lock:
                if epoch!=bridge.epoch or (manual and pressed<bridge.last_manual_at):
                    return {"ok":False,"message":"原提问已失效"}
                return self._ask(trigger,pressed,epoch,frame)
        except Exception as e:
            log.error("提问", TRIGGER_CN.get(trigger, trigger), e)
            self.banner(f"没问成：{type(e).__name__}", "bad")
            return {"ok": False, "message": str(e)}

    def _ask(self, trigger: str, pressed: float, epoch:int, frame=None) -> Dict[str, Any]:
        by_hand = trigger in ("ask","augment")
        def reject(message):
            if (by_hand and pressed==bridge.last_manual_at and epoch==bridge.epoch) or trigger=="test":self.banner(message,"warn")
            return {"ok":False,"message":message}
        if not cfg.get("bridge_enabled",True):
            return reject("AI 回答已停用，请先在设置里打开")
        if cfg.get("match_link"):
            if not by_hand:return reject("局内专用对话仅做静默同步和手动提问。")
            if not game_room.ready():return reject(match_chat.CHANGED)
        if not by_hand and not cfg.get("auto_enabled",True) and trigger!="test":
            return reject("自动提问已关闭")
        if trigger=="test":
            if self.playing or bridge.cur or bridge.pending:return reject("请在对局外、教练空闲时测试")
            if not bridge.ready():return reject("还没连接到 "+bridge.who())
            jid=uuid.uuid4().hex[:8]
            bridge.submit({"id":jid,"trigger":"test","champ":"","mode":"full","priority":False,"variant":"text",
                "prompt":'连接测试。只回复 JSON 对象 {"id":"'+jid+'","voice":"教练已就绪"}',"rules":"",
                "img_b64":"","mime":"image/jpeg","created_at":time.strftime("%H:%M:%S")})
            return {"ok":True,"message":"正在测试 "+bridge.who()+"，不读取画面"}
        s,keys,char=self.state,cfg["keys"],cfg.get("char_id","gemini")
        if trigger!="recap" and self.miss >= 8:return reject("对局数据中断，恢复后再提问")
        if trigger!="recap" and (not self.playing or not s):
            return reject("未检测到当前对局，没有截图或发送")
        if trigger=="death" and not s["me"]["dead"]:
            return reject("已经复活")
        if trigger=="augment" and s["mode"]!="KIWI":
            return reject("本模式没有海克斯三选一")
        jid=uuid.uuid4().hex[:8]
        if by_hand:
            if trigger=="augment":self.card.update(ranking=[],ranking_at=0.0,reroll="",not_best="")
        self.last_auto=pressed
        provider=bridge.by()
        split,rules=provider in ("gpt","claude","match"),""
        target_session=game_room.session_id() if provider=="match" else ""
        auto_scene=trigger in ("opening","patrol","death")
        requested_policy=cfg.get("send_images","never")
        policy=effective_picture(requested_policy)
        auto_mode=auto_variant()
        variant=("image" if trigger=="augment" or (trigger=="ask" and policy=="game") else auto_mode if auto_scene else "text")
        kiwi=bool(s and s["mode"]=="KIWI" and s["me"]["id"] in data.champs)
        aug_now=kiwi and trigger=="ask"
        img=None
        jpg=b""
        recognized=[]
        screen_note="纯文字"
        if auto_scene and variant!="image":
            screen_note="仅文字 · 自动发图关闭" if policy=="game" else "仅文字 · 图片权限"
        if trigger=="ask" and frame is False:
            variant="text"
            screen_note="仅文字 · "+(capture.failure() or "未能读取游戏画面")
        if variant=="image":
            try:
                img=frame if by_hand and frame is not None else shot(trigger)
                if img is None:screen_note="仅文字 · "+(capture.failure() or "画面不可用")
            except Exception as e:
                log.error("截图",TRIGGER_CN[trigger],e)
                screen_note="仅文字 · 截图失败（"+type(e).__name__+"）"
            if img is None:
                if trigger=="augment":return reject(screen_note.split(" · ")[-1])
                variant="text"
        if img is not None and policy=="never":
            recognized=card_reader.recognize(img,data.augments,timeout=2.4)
            ocr_at=time.monotonic()
            if len(recognized) not in SPOTS:return reject(card_reader.failure()+"，未发图。可重试或在设置中选择仅发牌面区域")
            variant="text"
            screen_note="仅牌名和完整文字 · 本机识别"
        elif img is not None:
            try:
                jpg=to_jpeg(img,img.width,94)
                screen_note=("牌面" if trigger=="augment" and policy=="cards" else "游戏原分辨率")+f" {img.width}×{img.height}"
            except Exception as exc:
                if trigger=="augment":return reject("原画面编码失败，未发送。可选择仅发牌面后重试")
                variant="text"
                screen_note="仅文字 · 原画面编码失败"
                log.error("截图","编码",exc)
            if trigger=="augment" and policy=="game":
                img=img.crop(capture._area((0,0,img.width,img.height),"augment",base.AUGMENT_CROP_BOX))
            if trigger=="augment":
                # 先花半秒认牌，才能把每张牌的数据交给 AI。认不出就给全部档次，让它看图对上。
                t0=time.monotonic()
                recognized=card_reader.recognize(img,data.augments,timeout=1.8)
                ocr_at=time.monotonic()
                if len(recognized) not in SPOTS or len(set(recognized))!=len(recognized):recognized=[]
                log.log("强化",("提问前认出 "+"、".join(recognized) if recognized else "提问前没认出牌名，改给全部档次")+f"，{time.monotonic()-t0:.1f} 秒",job=jid)
        if trigger == "recap":
            rep = self.recap.get("facts") or {}
            prompt = brain.recap_prompt(jid, rep, keys, char, [x["lesson"] for x in self.lessons(rep.get("id", "")) if x.get("lesson")])
        else:
            mem = {} if provider=="match" else read_json(base.MEMORY_PATH, {})
            cid = s["me"]["id"] if s else ""
            shop = brain.shopping(data, s, self.wanted()) if s else {"rows": [], "slots": 0, "gold": 0, "buy_now": [], "next": None}
            prompt = self.prompts.make(
                jid, "ask" if trigger == "test" else trigger, s, self.tr, keys, shop, char=char, profile=str((mem.get("profile") or {}).get("background", "")),
                note=str((mem.get("champion_notes") or {}).get(s["me"]["champ"], "")) if s else "", lessons=[] if provider=="match" else [x["lesson"] for x in self.lessons(cid) if x.get("lesson")],
                said=[] if provider=="match" else voice.gate.lines(), unfamiliar=bool(cid) and not self.familiar(cid),
                refs=self.refs(trigger, s) if s else [], aug_hint=self.aug_text(s,recognized if trigger=="augment" else None) if kiwi and (trigger in ("augment", "opening") or aug_now) else "", variant=variant, image=bool(jpg), local_said=self.said_local if trigger == "death" else "",
                force_full=trigger == "test", split=split, foes=self.watch.brief(), deep=deep.brief() if deep.enabled() and provider!="match" else "")
            rules = self.prompts.rules
            if provider=="match":
                rules=re.sub(r"(?m)^说话风格：.*$","沿用本对话已确认的角色口吻。",rules)
            if recognized:
                prompt=prompt.replace("截图里是强化选牌，一排三张或四张。认出每一张牌，",f"本机已准确识别{len(recognized)}张强化牌，")
                prompt="这次从左到右是 "+"、".join(recognized)+"。只比较这几张，语音优先说完整牌名。\n"+prompt
            if aug_now and jpg:
                prompt += "\n\n这次询问局势。三选一单独由 F7 分析，不要返回 ranking 或 reroll。"
        job = {"id": jid, "mode": "augment" if trigger == "augment" else "full", "trigger": trigger, "priority": by_hand, "prompt": prompt, "img_b64": base64.b64encode(jpg).decode("ascii"),
               "mime": "image/jpeg", "created_at": time.strftime("%H:%M:%S"), "variant": variant, "rules": rules, "champ": s["me"]["champ"] if s else ""}
        job["screen_note"]=screen_note
        job["epoch"]=epoch
        job["audio_generation"]=voice.mute_epoch
        job["game_clock"] = s.get("clock") if s else None
        job["pressed"]=pressed
        job["provider"]=provider
        if provider=="match":job["game_session"]=target_session
        if recognized:
            job["ocr"]=recognized
            job["ocr_at"]=ocr_at
        elif trigger=="augment":
            job["ocr_wait"]=threading.Event()
            job["ocr_until"]=time.monotonic()+2.6
        job["from_death"]=bool(s and s["me"]["dead"])
        if trigger!="recap" and (s is None or not self.playing or not self.state or s["sig"]!=self.state["sig"]):
            return reject("已切换对局，旧提问未发送")
        if job["from_death"] and trigger=="death" and not (self.state or {}).get("me",{}).get("dead"):
            return reject("已经复活，跳过之前的提问")
        if provider!=bridge.by() or requested_policy!=cfg.get("send_images","never") or (provider=="match" and target_session!=game_room.session_id()) or (auto_scene and auto_mode!=auto_variant()) or not cfg.get("bridge_enabled",True):
            return reject("设置已变化，本次提问取消")
        if not bridge.submit(job):return reject("已换到新的提问")
        if jpg and cfg.get("save_shots",False) and cfg.get("send_images")==policy and epoch==bridge.epoch:
            try:(DATA_DIR/"last_shot.jpg").write_bytes(jpg)
            except OSError:pass
        if by_hand:
            suffix=" · "+screen_note
            if bridge.ready():self.banner(f"{TRIGGER_CN[trigger]} · 正在等 {bridge.who()}"+suffix)
            elif provider=="claude":self.banner(claude.text(),"warn")
            elif provider=="gpt":self.banner(gpt.text(),"warn")
            else:self.banner("请检查 Gemini 插件和已绑定的页面","warn")

        if trigger=="augment":
            threading.Thread(target=self.quick_cards,args=(img,jid,s,recognized,job.get("ocr_wait")),daemon=True,name="local-cards").start()
        return {"ok":True,"id":jid,"message":self.note["text"]}

    def quick_cards(self,img,jid,s,recognized=None,gate=None):
        """云端分析与本地识别并行。识别不全就不猜，绝不覆盖已经返回的 AI 结论。"""
        try:
            names=recognized or card_reader.recognize(img,data.augments,timeout=2.4)
            if len(names) not in SPOTS or len(set(names))!=len(names):
                log.log("强化",card_reader.failure()+"，等待 AI 看图",job=jid)
                return
            if not recognized:
                log.job(jid, "recognition", ocr_at=time.monotonic())
            with bridge.lock:
                for job in [bridge.cur,*bridge.pending]:
                    if job and job["id"]==jid and not job.get("verified"):job["ocr"]=names
            self.card_gate(gate,jid)
            ranking=card_reader.rank(names,self.key(s["me"]["id"]),ref)
            if len(ranking)!=len(names):return
            with lock:
                if not self.playing or not self.state or self.state["sig"]!=s["sig"]:return
                if jid!=bridge.last_manual or jid in bridge.old:return
                if self.card.get("ranking_job")==jid:return
                if time.monotonic()-bridge.last_manual_at>JOB_TTL["augment"]:return
                current=next((q for q in [bridge.cur,*bridge.pending] if q and q["id"]==jid),None)
                if current and current.get("verified"):return
                for row in ranking:
                    row.setdefault("stat",ref.grade(self.key(s["me"]["id"]),row["name"]))
                    row.setdefault("rar",data.augments.get(row["name"],""))
                    row.setdefault("d",ref.aug(row["name"]).get("d",""))
                active=current and not current.get("card_error") and bridge.ready()
                self.card.update(ranking=ranking,ranking_at=time.time(),not_best="",reroll="本机预览，等 AI 结合当前阵容分析" if active else "本机识别结果，尚无 AI 推荐")
                if active:self.banner(f"本机已读出{len(names)}张牌 · 等待 "+bridge.who()+" 分析")
                elif current and not current.get("card_error"):self.banner("已显示本机结果 · "+bridge.who()+" 暂未连接")
                log.log("强化","本地预览已显示",job=jid)
        except Exception as e:
            log.log("强化","本地识别不可用，继续等待 AI","WARN",kind=type(e).__name__,job=jid)
        finally:
            self.card_gate(gate,jid)

    @staticmethod
    def card_gate(gate,jid):
        """本机认牌结束。AI 的首句如果早到了，现在就说。"""
        if not gate or gate.is_set():return
        with bridge.say_lock:
            with bridge.lock:
                gate.set()
                job=bridge.cur if bridge.cur and bridge.cur["id"]==jid else None
                text=job.pop("held","") if job and not job.get("verified") else ""
            if text:bridge.voice(jid,text)

    # ---- 用上回复
    def speak_reply(self, job: Dict[str, Any], text: str) -> bool:
        t, p = job["trigger"], PRIO[job["trigger"]]
        if t=="opening":
            self.opening_until=0.
            if self.state and self.state["me"]["dead"]:return False
        if t == "death" and self.state and not self.state["me"]["dead"] and brain.topic_of(text) == "gold":
            log.say(brain.clean_line(text)[0], TRIGGER_CN[t], False, "已经复活，买装备的话过时了", job=job["id"])
            return False
        if outdated_line(TRIGGER_CN[t],text):
            # 已完成的出装不再读。F7 必须保留核对过的牌名与方位。
            if t == "augment":
                head = re.split(r"[，,。！!；;]",text,maxsplit=1)[0]
                if bridge.first_pick(job, head) and not outdated_line(TRIGGER_CN[t], head):
                    text = head
                else:
                    return False
            else:
                log.say(brain.clean_line(text)[0], TRIGGER_CN[t], False, "这件装备已完成", job=job["id"])
                return False
        return voice.say(text, 2 if t == "recap" else p, TRIGGER_CN[t], job=job["id"],
                         limit=70 if t == "recap" else 60, until=job.get("until"),
                         match_epoch=job.get("epoch"), mute_epoch=job.get("audio_generation"),
                         death_count=len(self.tr.deaths) if t == "death" and job.get("from_death") else None)

    def take_reply(self, job: Dict[str, Any], obj: Dict[str, Any]) -> None:
        r = brain.normalize(obj, data, cfg["keys"], bool(self.state and self.state["alt_items"]))
        if r.get("unknown_items"):
            log.log("回复", f"装备名对不上官方表，没放进清单：{'、'.join(r['unknown_items'])}", "WARN", job=job["id"])
        if "epoch" in job and job["epoch"] != bridge.epoch:
            return
        if job["trigger"] == "recap":
            self.recap["ai"] = {k: r[k] for k in ("voice", "good", "fix", "lesson", "drill", "build") if r.get(k)}
            if "voice" in self.recap["ai"]:
                self.recap["ai"]["voice"] = brain.clean_line(self.recap["ai"]["voice"])[0]
            rep = self.recap.get("facts") or {}
            rows = self.book.get(rep.get("id") or rep.get("champ", "")) or []
            if rows:
                rows[-1].update({k: r[k] for k in ("lesson", "drill", "fix") if r.get(k)})
                write_json(LESSONS_PATH, self.book)
                # 复盘只保存在本机。
            self.banner("复盘好了")
            return
        if job["trigger"]=="augment" and job["id"]!=bridge.last_manual:return
        if self.state and (job.get("epoch") != bridge.epoch if "epoch" in job else job.get("champ") != self.state["me"]["champ"]):
            log.log("回复", "这是上一局的回答，没有显示", "WARN", job=job["id"])
            return
        with lock:
            self.current_advice(r, self.state)
            if "buy_next" in r and "buy_why" not in r:
                self.card["buy_why"] = ""
            for k in ("now", "why", "lesson", "choices", "buy_next", "buy_why", "skill_prio", "threats", "drill", "reroll", "aug_plan"):
                if k in r:
                    self.card[k] = r[k]
            if job["trigger"] == "ask" or r.get("choices"):
                self.card["choices"] = r.get("choices", [])
            elif job["trigger"] in ("death", "patrol"):
                self.card["choices"] = []
            if r.get("ranking"):
                for x in r["ranking"]:
                    seen=job.get("ocr",[])
                    if len(seen) in SPOTS and x["name"] in seen:
                        x["position"]=card_reader.PLACES[len(seen)][seen.index(x["name"])]
                    x["stat"] = ref.grade(self.key(self.state["me"]["id"]), x["name"]) if self.state else {}
                    x.update({k: ref.aug(x["name"]).get(k, "") for k in ("d", "tags")}, rar=data.augments.get(x["name"], ""))
                self.card["ranking"], self.card["ranking_at"] = r["ranking"], time.time()
                self.card["ranking_job"]=job["id"]
                self.card["reroll"]=r.get("reroll","")
                self.card["not_best"]=self.off_data(r) if self.state else ""
                if self.state and len(r["ranking"]) >= 2:
                    self.aug_seen(r["ranking"], self.state)

                else:
                    self.aug_wait = []
                log.log("强化", f"{len(r['ranking'])}张牌：" + "，".join(f"{x['name']}（{x['grade']}）" for x in r["ranking"]), job=job["id"])
            self.card["at"], self.card["from"] = time.strftime("%H:%M:%S"), TRIGGER_CN[job["trigger"]]
        if job["trigger"] == "death":
            self.death_told = True
        elif job["trigger"] in ("augment", "ask") and self.state and self.state["me"]["dead"] and not self.death_told:
            self.death_soon(4.0)  # 留几秒给重摇后再按 F7
        if job["trigger"] in ("ask","augment"):
            suffix=" · 已静音" if not cfg.get("voice_enabled",True) else " · 仅文字" if job.get("unspoken") else ""
        if job["trigger"]=="augment" and r.get("ranking"):
            top=r["ranking"][0]
            msg="首选 · "+({"左":"左边","中":"中间","右":"右边","最左":"最左边 ","左二":"左二 ","右二":"右二 ","最右":"最右边 "}.get(top.get("position"),""))+top["name"]
            self.banner(msg+suffix)
            key_finish(job,msg+suffix,True)
        elif job["trigger"]=="ask":
            msg=("教练建议 · "+str(r["now"])[:46] if r.get("now") else "教练已回答")+suffix
            self.banner(msg)
            key_finish(job,msg,True)
        elif job["trigger"]=="patrol":self.banner("局势已更新")
        else:self.banner(f"{TRIGGER_CN[job['trigger']]}已更新")

    # ---- 副屏
    def view(self) -> Dict[str, Any]:
        with lock:
            s = self.state
            card = self.current_advice(dict(self.card), s)
            banner = self.note
            if s and brain.obsolete_purchase(data,s,banner.get("text","")):
                banner = dict(banner,text="这件装备已完成，出装建议已更新")
            out: Dict[str, Any] = {"app": APP_NAME, "ver": VERSION, "time": time.strftime("%H:%M"), "banner": banner, "card": card, "feed": self.feed[:14],
                                   "recap": self.recap, "live": None, "shop": None, "pick": self.lcu["pick"]}
            cid, haste, levels = self.lcu["pick"], 0.0, None
            if s:
                shop = brain.shopping(data, s, self.wanted())
                cid, haste, levels = s["me"]["id"], s["stats"]["haste"], s["me"]["levels"]
                nxt = brain.next_skill(s, self.prio_skills()) if s["me"]["unspent"] > 0 and s["me"]["level"] <= 18 else ""
                read = brain.team_read(data, s["enemies"])
                foes = []
                out["shape"] = {"say": ref.compare([p["id"] for p in s["allies"]], [p["id"] for p in s["enemies"]], data), "mine": ref.shape([p["id"] for p in s["allies"]], data), "foes": ref.shape([p["id"] for p in s["enemies"]], data)}
                met = {}
                for p in s["enemies"]:
                    foes.append({**self.watch.cues.view(p,s["t"],self.watch), **{k: p[k] for k in ("champ", "id", "level", "k", "d", "a", "dead")}, "items": [{"id": i["id"], "n": i["n"], "p": (data.items.get(i["id"]) or {}).get("p", "")} for i in p["items"] if (data.items.get(i["id"]) or {}).get("t", 0) >= 900],
                                 "mods": ref.mod_text(p["id"], s["mode"]), "met": met.get(self.key(p["id"])), "tag": [t for t, l in (("肉", read["tank"]), ("回血", read["heal"]), ("魔法", read["magic"]), ("物理", read["phys"])) if p["champ"] in l]})
                aug = s["mode"] == "KIWI" and card["ranking"] and time.time() - card["ranking_at"] < (60 if s["me"]["dead"] else 30)
                out["live"] = {"clock": s["clock"], "mode": s["mode_cn"], "aram": s["aram"], "score": s["score"], "me": s["me"], "stats": s["stats"], "foes": foes, "read": read,
                               "deaths": self.tr.deaths[-1:] if s["me"]["dead"] else [], "fight": self.tr.in_fight(s["t"]), "next_key": cfg["keys"].get(nxt, "") if nxt else "", "aug_wait": self.aug_wait}
                out["hex"] = self.aug_plan(s)
                out["watch"] = self.watch.rank
                if self.playing and self.practice.match==s.get("sig"):out["focus"]=self.practice.board
                out["shop"] = {**shop, "rows": shop["rows"][:5], "from_ai": bool(card["buy_next"]), "from_deep": deep.wants()[1] if any(r["name"] in deep.wants()[0] for r in shop["rows"][:1]) else ""}
                out["phase"] = "augment" if aug else "dead" if s["me"]["dead"] else "alive"
            else:
                out["phase"] = "select" if cid else "recap" if self.recap else "lobby"
        out["guide"] = brain.guide_view(data, cid, cfg["keys"], haste, levels) if cid else {}
        if out["guide"]:
            out["guide"].update(self.extra(cid, s["mode"] if s else "KIWI"))
        out["about"] = ref.about()
        out["bench"] = self.lcu["bench"]
        out["lcu"] = {k: self.lcu[k] for k in ("online", "phase", "error")}
        out["bridge"] = bridge.snapshot()
        out["deep"] = deep.view(s)
        out["deep"]["game"] = self.game_mark
        out["deep"]["models"] = list(dict.fromkeys([*gpt.models, *gpt_deep.models]))
        out["hotkeys"]=key_state()
        if s and brain.obsolete_purchase(data,s,out["hotkeys"].get("result","")):
            out["hotkeys"] = dict(out["hotkeys"],result="装备已完成，出装建议已更新")
        out["voice"] = {"on": bool(cfg.get("voice_enabled", True)), "speaking": bool(voice.cur), "line": voice.cur["text"] if voice.cur else "", "last": voice.last, "engine": engine_ok(), "details":route.status(voice,cfg,base.release_info())}
        out["said"] = [x for x in log.speech if x["spoken"]][-6:][::-1]
        if s and out["said"] and brain.obsolete_purchase(data,s,out["said"][0]["text"]):
            out["said"] = []  # 保留日志，但不把过期的购买提醒持续显示为上次播报。
        out["cfg"] = {k: cfg[k] for k in ("voice_enabled", "char_id", "preset", "tts_engine", "bridge_enabled", "auto_enabled", "freq", "scale", "variant", "keys", "answer_by", "claude_model", "gpt_model","gpt_effort","save_shots","send_images","auto_no_images","enemy_alerts","speed_factor","emotion_alpha",
                      "deep_enabled", "deep_by", "deep_gpt_model", "deep_claude_model", "deep_effort")}
        out["cfg"].update({k:cfg[k] for k in (*route.CHOICES,*match_chat.match_events.OPTIONS)})
        out["cfg"].update({k:cfg[k] for k in ("room_display","room_subtitles","talk_subtitles")})
        out["cfg"]["team_intro"]=cfg.get("team_intro",True)
        out["cfg"]["audio_output"]=cfg["audio_output"]
        out["cfg"]["master_volume"]=cfg.get("master_volume",100)
        out["cfg"]["match_link"]=cfg.get("match_link",False)
        out["cfg"]["event_custom"]=list(cfg.get("event_rules",{}))
        return out


_engine_t, _engine_ok = -9.0, False


def engine_ok() -> bool:
    global _engine_t, _engine_ok
    mode=cfg.get("tts_engine")
    if mode!="indextts25":return True
    if time.monotonic() - _engine_t > 3:
        _engine_ok = base.index_ready(.2)
        _engine_t = time.monotonic()
    return _engine_ok


coach = Coach()
voice = Voice()
bridge = Bridge()


def lobby_blocked():
    return bool(stop.is_set() or coach.playing or coach.state or coach.lcu.get("phase") in lobby_chat.STOP_PHASES)


room_sound=room_audio.RoomSound(base,lobby_blocked)
speech_access=voice_grants.Book(cfg,coach_keys,route.cloud,lambda:write_json(CFG_PATH,cfg))


def restore_speech(*scopes):
    """Prepare exact approved voices without a cloud call. Never reconnect an AI conversation."""
    if voice.off or stop.is_set():
        return
    with route.MODE_LOCK:
        if (not scopes or "game" in scopes) and cfg.get("tts_engine")=="cloud":
            speech_access.restore("game", cfg.get("char_id"), voice.cloud)
        if (not scopes or "chat" in scopes) and cfg.get("chat_voice",{}).get("mode")=="cloud":
            speech_access.restore("chat", room_audio.actor(cfg), room_sound.session)



def cancel_chat(job):
    room_sound.interrupt(job)
    with voice.cond:
        voice.invalidate(job)
        if getattr(voice,"caption_job","")==job:
            voice.board.clear()
            voice.caption_job=""
        if voice.last.get("source")==lobby_chat.SOURCE:
            voice.last=dict(at="",ok=True,ms=0,text="",error="")


def read_filters():
    f=DATA_DIR/"lobby_filters.json"
    return read_json(f,None) if f.exists() else dict(lobby_chat.DEFAULT)


def save_filters(data):
    f=DATA_DIR/"lobby_filters.json"
    write_json(f,data)
    if read_json(f,None)!=data:raise OSError()


def speak_in_room(text,job):
    queued=room_sound.request(cfg,voice,text,job)
    if not queued and not voice.off and not lobby_blocked() and cfg.get('room_subtitles',True):
        with voice.cond:
            if job not in voice.cancelled and not lobby_blocked():
                voice.room_board.publish_chat(job,text,cfg)
    return queued


lounge=lobby_chat.Lounge(lambda:room_audio.actor(cfg),lobby_blocked,read_filters,save_filters,
                        speak_in_room,cancel_chat)
def stop_desk():
    voice.input_stop+=1
    if voice.desk_job:
        cancel_chat(voice.desk_job)
        voice.desk_job=""
    if not lounge.enabled:room_sound.end(cfg)


def room_end():
    linked.close()
    voice.room_board.clear()
    voice.input_stop+=1
    if voice.desk_job:
        cancel_chat(voice.desk_job)
        voice.desk_job=""
    room_sound.end(cfg)

class LinkedRoom:
    """One manual, revocable chat lease per screen. Only the target binding persists."""
    def __init__(self):
        self.session=route.cloud.Session()
        self.owner=None
        self.busy=threading.Lock()
        self.generation=0
        self.job=""
        self.receipt=None

    def close(self):
        old,self.owner=self.owner,None
        if old and old.get("warm") is not None:old["warm"].close()
        self.receipt=None
        self.session.reset()
        self.interrupt()

    def interrupt(self):
        self.generation+=1
        if self.job:
            cancel_chat(self.job)
            self.job=""
        voice.room_board.clear()

    def alive(self,item,epoch):
        return (self.owner is item and self.generation==epoch and not lobby_blocked()
                and item["actor"]==room_audio.actor(cfg))

    def plan(self,actor):
        if lobby_blocked() or actor!=room_audio.actor(cfg):
            raise conversation_link.RelayError("角色或局内状态已变化，未连接。")
        target=coach_keys.conversation(dict(action="lookup-target",actor=actor),actor,lobby_blocked)
        if not target.get("ok"):raise conversation_link.RelayError(target["message"])
        if target.get("conflict"):raise conversation_link.RelayError(target["conflict"])
        if not target.get("revision"):return dict(ok=True,actor=actor,bound=False)
        value=dict(ok=True,bound=True,actor=actor,provider=target["provider"],target=target["target"],
                   alias=target["alias"],revision=target["revision"],voices=[],default="")
        if target["provider"] not in ("codex-local","neon","opus","claude-code"):return value
        value["role"]=role_cards.info(actor,target["provider"],target["target"])
        profile=dict(context="chat",actor=actor)
        saved=coach_keys.profile(dict(profile,action="chat-model"),actor,lobby_blocked)
        if not saved.get("ok"):raise conversation_link.RelayError(saved["message"])
        if saved.get("model"):
            value["default"]=saved["model"]
            status=coach_keys.manage({"action":"status"},lobby_blocked)
            if not status.get("ok"):raise conversation_link.RelayError(status["message"])
            for model,label in route.cloud.MODELS.items():
                record=coach_keys.profile(dict(profile,action="lookup-voice",model=model),actor,lobby_blocked)
                if not record.get("ok"):raise conversation_link.RelayError(record["message"])
                if not record.get("revision"):continue
                for chat in (True,False):
                    slot=coach_keys.voice_slot(model,chat)
                    rev=status["revisions"].get(slot)
                    if not rev:continue
                    # The GUI sees only an opaque revision for a saved key. No voice text is sent here.
                    value["voices"].append(dict(model=model,label=label,voice=record["voice"],
                        voice_revision=record["revision"],slot=slot,stored=rev,source="局外密钥" if chat else "局内密钥"))
        value["approved"]=speech_access.choices(value)
        return value

    def prepare_role(self,data):
        """One visible dispatch. Never send a draft or activate TTS while setting the role."""
        reject=conversation_link.RelayError
        actor=data.get("actor")
        if not self.busy.acquire(False):raise reject("正在等待上一次请求，请勿重复发送。")
        try:
            with route.MODE_LOCK,lounge.guard:
                if self.owner or lounge.enabled or lounge.busy or conversation_link.BUSY.locked():
                    raise reject("请先关闭当前聊天，等待上一条消息处理完。")
                plan=self.plan(actor)
                if "role" not in plan:raise reject("请先绑定一条空闲专用对话。")
                c=plan["role"]
                epoch=voice.input_stop
                def active():
                    return not lobby_blocked() and not lounge.enabled and not self.owner and (
                        voice.input_stop==epoch and room_audio.actor(cfg)==actor)
                if not active():raise reject("角色或局内状态有变化，未发送。")
                reservation=role_cards.reserve(plan,data)
                dest=plan["target"]
            answer=""
            if reservation:
                payload=dict(provider=plan["provider"],target=dest,confirmTarget=dest,
                             text=reservation[2],confirmed=True,idle=True)
                # No client-provided prompt or file path. The dedicated message has a higher limit.
                try:result=conversation_link.send(payload,active,card=True,**conversation_link.preference(cfg,"lobby"))
                except conversation_link.NotSent:
                    role_cards.restore_unsent(reservation)
                    raise
                with route.MODE_LOCK,lounge.guard:
                    if not active() or self.plan(actor).get("revision")!=plan["revision"]:
                        raise reject("已停止等待。请在原对话核对是否收到设置。")
                    role_cards.finish(reservation,c["ack"],result)
                    answer=conversation_link.clean(result.get("reply",""))[:260]
            role=role_cards.info(actor,plan["provider"],dest)
            return dict(ok=True,role=role,answer=answer)
        finally:self.busy.release()

    def begin(self,data):
        reject=conversation_link.RelayError
        with route.MODE_LOCK,lounge.guard:
            actor=data.get("actor")
            if self.owner or self.busy.locked() or lounge.enabled or lounge.busy or conversation_link.BUSY.locked():
                raise reject("请先关闭当前聊天或等待正在发送的消息结束。")
            plan=self.plan(actor)
            provider=plan.get("provider")
            if (not plan.get("bound") or provider not in ("codex-local","neon","opus","claude-code")
                or any(plan.get(k)!=data.get(k) for k in ("revision","target","provider"))
                or data.get("consent") is not True or data.get("idle") is not True):
                raise reject("请重新核对角色和空闲对话。未授权发送。")
            suffix=role_cards.check(plan,data)
            if not plan["role"]["ready"] or plan["role"]["suffix"]!=suffix:
                raise reject("角色设定尚未确认。请先发送设定或核对已有记录。")
            mode=data.get("mode")
            if mode not in ("text","indextts25","cloud"):raise reject("请选择聊天的声音方式。")
            account=None
            choice=data.get("choice")
            if mode!="text":
                endpoint=room_sound.view(cfg,voice)["endpoint"]
                if not cfg.get("voice_enabled") or voice.off or not endpoint.get("ready"):
                    raise reject("语音已关闭或设备未连接。请先选择输出设备，或改用仅文字。")
            if mode=="cloud":
                if choice not in plan["voices"]:
                    raise reject("云端音色已变更，请重新核对。")
                reuse=data.get("reuse") is True
                if reuse and plan["voices"].index(choice) not in plan.get("approved",[]):
                    raise reject("已记住的授权有变化，未连接。请重新核对。")
                if not reuse and (data.get("cost") is not True or
                        choice["model"] in workshop.MODELS and data.get("first") is not True):
                    raise reject("云端设置有变化或未确认费用，请重新核对。")
                model=choice["model"]
                record=coach_keys.profile(dict(action="lookup-voice",actor=actor,context="chat",model=model),actor,lobby_blocked)
                if record.get("revision")!=choice["voice_revision"]:raise reject("音色绑定已变化，请重新选择。")
                try:
                    key=coach_keys.resolve(dict(stored=choice["stored"],space=record["space"]),choice["slot"])
                    account=route.cloud.Account(dict(cloud_model=model,cloud_voice="custom"),key,record["voice"],record["space"])
                except (route.cloud.CloudError,coach_keys.Unavailable) as exc:raise reject(str(exc)) from None
            if lobby_blocked() or room_audio.actor(cfg)!=actor:raise reject("状态已改变，未连接。")
            if account and reuse:
                scope=speech_access.sources(plan).get(plan["voices"].index(choice))
                if not scope:raise reject("授权已变化，未接通语音。请重新核对。")
                try:speech_access.watch(scope,account)
                except voice_grants.ConsentError as exc:raise reject(str(exc)) from None
            if account and not reuse:
                intent=dict(actor=actor,model=model,stored=choice["stored"],space=record["space"],
                            preset="custom",accept=data.get("cost"),acceptFirstUse=data.get("first"),
                            remember=data.get("remember"))
                try:speech_access.save("bound",actor,intent,account,choice["slot"],plan["revision"])
                except voice_grants.ConsentError as exc:raise reject(str(exc)) from None
            stop_desk()
            if account:self.session.enable(account)
            self.generation+=1
            self.owner=dict(token=uuid.uuid4().hex,actor=actor,target=plan["target"],provider=provider,
                            revision=plan["revision"],cardRev=plan["role"]["rev"],mode=mode,choice=choice if account else None,
                            warm=conversation_link.Warm(plan["target"]) if provider=="codex-local" else None)
            self.receipt=None
            return dict(ok=True,token=self.owner["token"],message="已选择绑定对话。输入后点发送，才会使用当前账号。")

    def bill_for_chat(self):
        # Opening a connection or exchanging the role card is not a chat charge.
        with lounge.guard:
            if not self.owner:return None
            if not self.receipt:self.receipt=usage_book.start("chat")
            return self.receipt

    def request(self,data):
        reject=conversation_link.RelayError
        task=data.get("action")
        with lounge.guard:
            item=self.owner
            if not item or data.get("token")!=item["token"]:
                raise reject("这次连接已结束，请重新连接目标。")
            if task=="bound-end":
                self.close()
                room_sound.end(cfg)
                voice.input_stop+=1
                return dict(ok=True)
            if task=="bound-stop":
                self.interrupt()
                voice.input_stop+=1
                return dict(ok=True)
            if task!="bound-send" or data.get("confirmSend") is not True or not self.alive(item,self.generation):
                raise reject("对话状态已变化，未发送。")
            if not self.busy.acquire(False):raise reject("正在等上一条回复，请勿重复提交。")
            self.interrupt()
            epoch=self.generation
        try:
            active=lambda:self.alive(item,epoch)
            plan=self.plan(item["actor"])
            if (plan.get("revision")!=item["revision"] or plan.get("target")!=item["target"]
                    or not plan.get("role",{}).get("ready") or plan["role"]["rev"]!=item["cardRev"]
                    or item["choice"] is not None and item["choice"] not in plan.get("voices",[])):
                with lounge.guard:
                    if self.owner is item:self.close()
                raise reject("本机绑定已经更改，未发送。请重新连接。")
            payload=dict(provider=item["provider"],target=item["target"],confirmTarget=item["target"],
                         text=data.get("text"),confirmed=True,idle=True)
            conversation_link.validate(payload)
            with lounge.guard:
                if not active():raise reject("当前连接已结束，未发送。")
                self.bill_for_chat()
            waiting=time.monotonic()
            result=conversation_link.send(payload,active,item.get("warm"),**conversation_link.preference(cfg,"lobby"))
            elapsed=round((time.monotonic()-waiting)*1000)
            with lounge.guard:
                if not active():raise reject("已停止等待，发送状态请到原对话核对。")
                answer=conversation_link.clean(result.get("reply",""))
                result=dict(result,reply=answer,spoken=False,answer_ms=elapsed)
                if answer:
                    text=answer[:110].strip()
                    self.job="bound-"+uuid.uuid4().hex
                    opts=dict(_session=self.session,tts_engine=item["mode"],_bill=self.receipt,_answer=elapsed)
                    if item["mode"]!="text" and not route.cloud.unsafe(text):
                        result["spoken"]=room_sound.request(cfg,voice,text,self.job,direct=opts)
                    if not result["spoken"] and cfg.get("room_subtitles",True) and active():
                        voice.room_board.publish_chat(self.job,text,cfg)
                    if not result["spoken"]:result["message"]="已收到回复。当前仅显示文字。"
                return result
        finally:self.busy.release()


linked=LinkedRoom()
game_room=match_chat.MatchRoom(sys.modules[__name__])
review_audio=deep_read.Reader(sys.modules[__name__])
deep.match_session=lambda:game_room.session_id()
deep.detail_target=lambda:game_room.detail_target()

def effective_picture(policy):
    if not cfg.get("match_link"):return policy
    return policy if game_room.ready() and game_room.cached and game_room.cached[3] in match_chat.IMAGES else "never"

lounge.on_open=lambda:setattr(lounge,"receipt",usage_book.start("chat"))
lounge.on_close=room_end


# Use the normal UI poll as a lease. A crashed webview cannot strand chat-only GPU or cloud use.
_last_client=time.monotonic()
def touch_client():
    global _last_client
    _last_client=time.monotonic()


def drop_orphan_room():
    item=linked.owner
    if item and item.get("warm") is not None:item["warm"].expire()
    if time.monotonic()-_last_client>45:
        with lounge.guard:
            if time.monotonic()-_last_client>45 and (lounge.enabled or lounge.busy or
                    room_sound.borrowed or voice.desk_job or room_sound.session.account or linked.owner):
                lounge.stop()

gpt.bridge=bridge
claude.bridge, claude.banner = bridge, coach.banner
claude.wanted = lambda: coach.playing and bool(cfg.get("bridge_enabled"))
deep.context, deep.on_items = lambda why: coach.deep_context(why), lambda sec: coach.deep_items(sec)
deep.playing = lambda: coach.playing
claude_deep.banner, claude_deep.wanted = coach.banner, lambda: deep.by() == "claude" and deep.enabled() and deep.needed()


# ================================================================ 按键
key_manager=hotkeys.Manager()
key_guard=threading.RLock()
key_result={}
key_names={"ask":"F6","augment":"F7","voice":"F8"}


def key_state():
    snap=key_manager.snapshot()
    with key_guard:
        return {**snap, **key_result}


def hotkey_loop() -> None:
    if not base.IS_WIN:return
    while not stop.is_set():
        try:
            key_manager.loop(stop,lambda:bool(coach.playing),press,foreground=capture.front)
        except Exception as exc:
            log.error("按键","热键监听恢复中",exc)
        if stop.wait(1.):return


def key_update(when,what,source,message,ok,*,final=False):
    with key_guard:
        if when>=key_result.get("ts",-1) and when!=key_result.get("finished"):
            key_result.update(ts=when,last_key=key_names[what],last_at=(key_result["last_at"] if key_result.get("ts")==when else time.strftime("%H:%M:%S")),
                              last_source=source,result=str(message)[:150],ok=bool(ok),
                              finished=when if final or not ok or what=="voice" else None)
    return {"ok":bool(ok),"message":message}


def key_finish(job,msg,ok):
    if job.get("trigger") not in ("ask","augment"):return
    when=job.get("pressed")
    with key_guard:
        if when is None or when!=key_result.get("ts") or when==key_result.get("finished"):return
        key_result.update(result=msg[:150],ok=bool(ok),finished=when)
    log.log("按键",key_names[job["trigger"]]+(" · 已完成" if ok else " · 未完成 · "+msg[:90]),"INFO" if ok else "WARN",job=job.get("id"))


def local_cards(now,sig,epoch):
    """One local, guarded F7 preview. No screenshot files, AI queue or provider call."""
    def valid():
        return (not stop.is_set() and not cfg.get("bridge_enabled") and bridge.epoch==epoch
                and bridge.last_manual_at==now and coach.playing and coach.miss<8
                and (coach.state or {}).get("sig")==sig and (coach.state or {}).get("mode")=="KIWI"
                and time.monotonic()-now<7)
    if not valid():return
    try:
        frame=capture.game_image("augment",base.AUGMENT_CROP_BOX,allow_visible=True)
        if frame is None:
            if valid():coach.banner(capture.failure()+" · 未发图","warn")
            return
        try:names=card_reader.recognize(frame,data.augments,timeout=2.4)
        finally:frame.close()
        if not valid():return
        if len(names) not in SPOTS or len(set(names))!=len(names):
            coach.banner("未识别完整牌面，请等卡牌显示完整后重试 · 仅本机","warn")
            return
        rows=card_reader.rank(names,coach.key(coach.state["me"]["id"]),ref)
        if len(rows)!=len(names):return
        for row in rows:
            row.update(rar=data.augments.get(row["name"],""),why="按屏幕位置显示 · 仅本机")
        with lock:
            if not valid():return
            coach.aug_seen(rows,coach.state)
            coach.card.update(ranking=rows,ranking_at=time.time(),not_best="",reroll="本机预览 · 仅按位置显示")
            coach.banner("已在本机识别牌名，未发送画面。")
    except Exception:
        if valid():coach.banner("本机识别未完成，请检查 Windows 中文 OCR。","warn")


def manual_task(what,now,source,sig,epoch):
    provider,policy=bridge.by(),effective_picture(cfg.get("send_images","never"))
    def valid():
        return (not stop.is_set() and epoch==bridge.epoch and now>=bridge.last_manual_at and coach.playing
                and (coach.state or {}).get("sig")==sig and cfg.get("bridge_enabled",True)
                and provider==bridge.by() and policy==effective_picture(cfg.get("send_images","never")) and (provider!="match" or game_room.ready()))
    def fail(reason):
        key_update(now,what,source,reason,False)
        if now>=bridge.last_manual_at and coach.playing:coach.banner(reason,"warn")
        log.log("按键",key_names[what]+" · "+reason,"WARN",source=source)
    try:
        if not valid():return fail("对局、设置或提问已变化，已跳过")
        if what=="augment" and coach.state["mode"]!="KIWI":
            return fail("当前模式没有海克斯三选一")
        frame=None
        # 所有人工入口走同一条路径。只抓已核验的可见游戏区域，不要求前台焦点。
        if what=="augment" or policy=="game":
            attempts=0
            deadline=now+(5. if what=="augment" else .45)
            last_reason=""
            while True:
                if not valid():return fail("对局、设置或提问已变化，未发送")
                attempts+=1
                try:
                    frame=capture.game_image("augment_full" if what=="augment" and policy=="game" else what,base.AUGMENT_CROP_BOX,allow_visible=True)
                    reason=capture.failure() or "暂时找不到可见游戏窗口"
                except Exception as exc:
                    reason="游戏截图失败（"+type(exc).__name__+"）"
                if frame is not None:
                    log.log("截图",key_names[what]+f" · 已读取游戏区域 {frame.width}×{frame.height} · 第 {attempts} 次 · {round((time.monotonic()-now)*1000)} ms",source=source)
                    break
                left=deadline-time.monotonic()
                if left<=0:
                    if what=="augment":return fail(reason+"。未发送图片，保持牌面都可见后再按 F7")
                    frame=False  # 明确只发文字，禁止在 _ask 再走旧的前台截图
                    break
                if reason!=last_reason:
                    last_reason=reason
                    log.log("截图",key_names[what]+" · "+reason+" · 自动重试","WARN",source=source,cover=capture.covered_by())
                    msg=reason+("。5 秒内自动重试，无需再按" if what=="augment" else "。若仍不可见将只问文字")
                    key_update(now,what,source,msg,True)
                    coach.banner(msg,"warn")
                if stop.wait(min(left,.09 if attempts<3 else .24 if attempts<7 else .45)):return
        if not valid():return fail("对局、设置或提问已变化，未发送")
        result=coach.ask(what,now,frame) if frame is not None else coach.ask(what,now)
        if not result.get("ok"):
            return fail(result.get("message") or "未发送")
        key_update(now,what,source,result["message"],True)
        log.log("按键",key_names[what]+" · 已提交",source=source,job=result.get("id"))
    except Exception as e:
        log.error("按键","处理问题",e)
        fail("处理失败，请查看日志")


def feedback_tone(hz,ms):
    if route.can_caption(voice,cfg) or voice.off or not cfg.get("voice_enabled",True):return
    generation=voice.mute_epoch
    key=cfg.get('audio_output',route.device.NONE)
    def cancelled():
        return stop.is_set() or generation!=voice.mute_epoch or key!=cfg.get('audio_output') or not cfg.get("voice_enabled",True)
    threading.Thread(target=voice.outputs.alert,args=(key,cancelled,hz,ms),daemon=True).start()


def press(what: str, source="副屏") -> Dict[str, Any]:
    if what not in key_names:return {"ok":False,"message":"未知按键"}
    now=time.monotonic()
    with key_guard:
        if now-coach.last_key.get(what,-1)<.22:
            return {"ok":True,"message":"已收到，无需连续按键"}
        # Python 3.11 在本机的单调时钟有 15.6 ms 粒度，同一刻的不同键也需要各自的回执。
        now=max(now,key_result.get("ts",-1)+1e-6)
        coach.last_key[what]=now
    fg=key_manager.snapshot().get("last_game_front") if source in ("系统热键","轮询") else None
    log.log("按键",key_names[what]+" · 已收到",source=source,phase="对局" if coach.playing else "局外",game_front=fg)
    if what=="voice":
        cfg["voice_enabled"]=not cfg.get("voice_enabled",True)
        write_json(CFG_PATH,cfg)
        if not cfg["voice_enabled"]:voice.hush()
        if cfg["voice_enabled"]:feedback_tone(700,45)
        msg="语音已打开" if cfg["voice_enabled"] else "语音已关闭"
        coach.banner(msg)
        return key_update(now,what,source,msg,True)
    if (what=="augment" and not cfg.get("bridge_enabled") and coach.playing and coach.state
            and coach.state.get("mode")=="KIWI" and coach.miss<8):
        bridge.replace_manual(now)
        coach.card.update(ranking=[],ranking_at=0.0,reroll="")
        threading.Thread(target=local_cards, args=(now,coach.state["sig"],bridge.epoch), daemon=True).start()
        return key_update(now,what,source,"正在本机读取牌面，不上传",True)
    if not coach.playing or not coach.state or not cfg.get("bridge_enabled",True):
        reason="按键已收到，等待进入对局" if not coach.playing or not coach.state else "按键已收到，请在设置中打开 AI 回答"
        coach.banner(reason,"warn")
        return key_update(now,what,source,reason,False)
    if coach.miss >= 8:
        return key_update(now,what,source,"对局数据中断，恢复后再提问",False)
    state=coach.state
    sig=state["sig"]
    epoch=bridge.epoch
    bridge.replace_manual(now)
    if what=="augment":coach.card.update(ranking=[],ranking_at=0.0,reroll="")
    feedback="正在读取可见牌面" if what=="augment" else "已收到，正在整理局面"
    coach.banner(feedback)
    result=key_update(now,what,source,feedback,True)
    feedback_tone(980 if what=="augment" else 860,35)
    threading.Thread(target=manual_task,args=(what,now,source,sig,epoch),daemon=True,name="manual-"+what).start()
    return result


# ================================================================ 接口
app = FastAPI(title=APP_NAME, docs_url=None, redoc_url=None, openapi_url=None)
_session_key = secrets.token_urlsafe(32)

@app.middleware("http")
async def only_local(req: Request, call_next: Any) -> Any:
    """别的网页不能借浏览器来操作教练。"""
    host=req.headers.get("host","")
    if not re.fullmatch(r"(127\.0\.0\.1|localhost)(:\d+)?",host,re.I):
        return JSONResponse({"ok":False,"error":"请从本机地址打开教练"},status_code=403)
    origin=req.headers.get("origin")
    if origin is not None and origin!="http://"+host:
        return JSONResponse({"ok":False,"error":"仅接受本机教练页面请求"},status_code=403)
    if req.headers.get("sec-fetch-site","none") not in ("same-origin","none"):
        return JSONResponse({"ok":False,"error":"页面来源不匹配"},status_code=403)
    if req.method not in ("GET","HEAD") and not secrets.compare_digest(
            req.headers.get("x-hex-session","").encode(), _session_key.encode()):
        return JSONResponse({"ok":False,"message":"请刷新当前教练页面。"},status_code=403)
    return await call_next(req)


class Patch(BaseModel):
    updates: Dict[str, Any]


class Bye(BaseModel):
    ver: str = ""


class VoicePreview(BaseModel):
    mood: str = "proud"


class Say(BaseModel):
    text: str = ""


class Early(BaseModel):
    job_id: str = ""
    voice: str = ""


class Reply(BaseModel):
    job_id: str = ""
    reply_text: str = ""
    reply_sig: str = ""
    partial: bool = False


class Report(BaseModel):
    job_id: str = ""
    status: str = "done"
    detail: str = ""


class Stage(BaseModel):
    job_id: str = ""
    stage: str = ""
    detail: str = ""


@app.get("/")
def page() -> Response:
    html=(V3 / "ui.html").read_text(encoding="utf8").replace("__HEX_SESSION__",_session_key)
    return HTMLResponse(html,headers={
        "Cache-Control": "no-store","X-Frame-Options":"DENY","Content-Security-Policy":"frame-ancestors 'none'"})


@app.get("/api/health")
def api_health() -> Dict[str, Any]:
    return {"ok": True, "app": APP_NAME, "ver": VERSION}


@app.get("/api/state")
def api_state() -> Dict[str, Any]:
    touch_client()
    out=coach.view()
    out["key_store_version"]=1
    out["coach_revision"]=12
    out["coach_patch"]=2
    out["room_models"]={room:cfg.get(room+"_gpt",{}) for room in ("match","lobby")}
    out["speech_access"]=speech_access.status()
    out["edition"]="Hex"
    out["game_chat"]=game_room.view()
    out["review_audio"]=review_audio.state()
    out["linked_on"]=linked.owner is not None
    out["lobby_chat"]=lounge.snapshot()
    out["memory"]=base.coach_memory.headroom()
    voice.workshop.expire()
    out["cloud_clips"]=voice.clips.status()
    out["chat_audio"]=room_sound.view(cfg,voice)
    out["chat_audio"]["subtitle"]=voice.room_board.state()
    return out


def lounge_audio_action(data):
    # The separate lobby route must have its own explicit fee approval.
    action=data.get('action')
    with route.MODE_LOCK,lounge.guard:
        if linked.owner and action in ("voice-off","voice-on","voice-options"):
            linked.close()
            room_sound.end(cfg)
            voice.input_stop+=1
        if action=='voice-off':
            lounge.cancel()
            room_sound.session.reset()
            if not speech_access.clear("chat"):
                return lounge.result(False,"已停止局外语音，保存撤销状态失败，请检查存储。")
            return lounge.result(True,"已撤销独立局外播报授权，保留密钥和音色。")
        if lobby_blocked():
            lounge.stop()
            return lounge.result(False,"请回到局外再操作")
        if action=='voice-options':
            raw=data.get('options')
            after=room_audio.preferences(raw,base.CHAR_MAP)
            if raw!=after:return lounge.result(False,"局外声音设置无效")
            old=cfg.get("chat_voice",room_audio.PREF)
            if old!=after:
                selected=after['output']
                if (old['output']!=selected and selected not in ("follow",route.device.NONE)
                        and not voice.outputs.current(selected,True)["ready"]):
                    return lounge.result(False,"这个输出设备已断开")
                next_role=cfg["char_id"] if after["actor"]=="follow" else after["actor"]
                if next_role!=room_audio.actor(cfg) and not speech_access.clear("chat","bound"):
                    return lounge.result(False,"未能撤销旧角色授权，未切换角色。")
                if old['actor']!=after['actor']:
                    lounge.stop()
                else:
                    lounge.cancel()
                    room_sound.end(cfg)
                cfg['chat_voice']=after
                restore_speech("chat")
                write_json(CFG_PATH,cfg)
                lounge.note="局外偏好已保存。等你追问或换一条。" if lounge.enabled else "已保存，只影响局外聊天。"
            return lounge.result(True,lounge.note)
        if action=='voice-on':
            if cfg.get("chat_voice",{}).get("mode")!="cloud" or voice.off or data.get('accept') is not True:
                return lounge.result(False,"请先选择局外云端并单独确认费用")
            if data.get("actor",room_audio.actor(cfg))!=room_audio.actor(cfg):
                return lounge.result(False,"角色已变化，请重新核对音色。")
            model,preset=data.get("model"),data.get("preset")
            if (not all(isinstance(data.get(k,""),str) for k in ("model","preset","key","space","voice"))
                    or model not in route.cloud.MODELS or preset not in route.cloud.VOICES):
                return lounge.result(False,"请选择受支持的云端音色")
            if preset=="custom" and model in workshop.MODELS and data.get("acceptFirstUse") is not True:
                return lounge.result(False,workshop.FEE+"。请单独确认。")
            try:
                share=data.get("useGameKey") is True
                if share and ("stored" not in data or data.get("key","")!=""):
                    return lounge.result(False,"请核对局内已保存的普通密钥。")
                slot=coach_keys.voice_slot(model,not share)
                secret=coach_keys.resolve(data,slot)
                account=route.cloud.Account({"cloud_model":model,"cloud_voice":preset},secret,data.get("voice",""),data.get("space",""))
                account.slot=slot
                remembered=speech_access.save("chat",room_audio.actor(cfg),data,account,slot)
            except (route.cloud.CloudError,coach_keys.Unavailable,voice_grants.ConsentError) as e:
                return lounge.result(False,str(e))
            lounge.cancel()
            room_sound.session.enable(account)
            lounge.note="已记住局外语音授权，换角色或撤销前有效。" if remembered else "仅本次局外启用，结束聊天后失效。"
            return lounge.result(True,lounge.note)
        return lounge.result(False,"未知操作")


def chat_command(data):
    if data.get("action") in ("voice-options","voice-on","voice-off"):
        return lounge_audio_action(data)
    if linked.owner and data.get("action")=="open":
        return lounge.result(False,"请先断开绑定聊天，再开启趣事。")
    if data.get("action")=="open" and not lobby_blocked():
        restore_speech("chat")
    return lounge.request(data)


@app.post("/api/lobby-chat")
async def api_lobby_chat(req: Request):
    h=req.headers
    if h.get('origin')!='http://'+h.get('host','') or h.get('x-coach-voice')!='1' or not h.get('content-type','').startswith('application/json'):
        return {"ok":False,"message":"请从本机教练的局外聊天窗口操作"}
    try:
        if not 1<=int(h.get('content-length',0))<=4096:raise ValueError()
        data=json.loads(await req.body())
        if not isinstance(data,dict) or not isinstance(data.get("action"),str):raise ValueError()
    except (TypeError,ValueError,RecursionError):
        return {"ok":False,"message":"请检查输入"}
    touch_client()
    epoch=voice.input_stop
    def command():
        if data.get("action") in ("open","ask","next","voice-on") and epoch!=voice.input_stop:
            return {"ok":False,"message":"本次操作已取消"}
        return chat_command(data)
    result=await run_in_threadpool(command)
    result["audio"]=room_sound.view(cfg,voice)
    result["audio"]["subtitle"]=voice.room_board.state()
    return JSONResponse(result,headers={"Cache-Control":"no-store"})


@app.get("/api/characters")
def api_characters() -> List[Dict[str, Any]]:
    return [{"id": c["id"], "name": c["name"], "role": c["role"], "accent": c["accent"], "presets": {k: {"title": v[0], "ok": os.path.isfile(v[1])} for k, v in c["presets"].items()}} for c in base.CHARACTERS]


@app.get("/api/champs")
def api_champs() -> List[Dict[str, Any]]:
    return [{"id": i, "name": c["n"], "title": c["t"], "role": data.guides[i]["role"], "tags": c["tags"], "know": coach.familiar(i), "played": len(coach.lessons(i)), "win": ref.champ(c["k"]).get("win"), "rank": ref.champ(c["k"]).get("rank"), "mine": {}} for i, c in data.champs.items()]


@app.get("/api/guide/{cid}")
def api_guide(cid: str) -> Dict[str, Any]:
    g = brain.guide_view(data, cid, cfg["keys"])
    if g:
        g.update(coach.extra(cid))
    return g


@app.post("/api/know/{cid}/{yes}")
def api_know(cid: str, yes: int) -> Dict[str, Any]:
    if cid in data.champs:
        cfg.setdefault("know", {})[cid] = bool(yes)
        write_json(CFG_PATH, cfg)
    return {"ok": True}


ALLOWED = {
    **dict.fromkeys(match_chat.match_events.OPTIONS,bool),
    "master_volume":int,"room_subtitles":bool,"talk_subtitles":bool,"room_display":("primary","active"),
    "voice_enabled": bool, "auto_enabled": bool, "bridge_enabled": bool, "auto_watch_enabled": bool,
    "freq": ("少", "标准", "多"), "variant": ("auto", "text", "brief", "image"), **route.CHOICES,
    "team_intro":bool,"enemy_alerts":bool, "auto_no_images":bool, "speed_factor":float, "emotion_alpha":float, "send_images":("never","cards","game"),
    "answer_by": ("claude","gpt"),"gpt_model":str, "gpt_effort":("low","medium","high"),"save_shots":bool, "claude_model": tuple(claude_cli.MODELS), "char_id": tuple(base.CHAR_MAP), "preset": ("A", "B", "C"), "scale": float,
    "deep_enabled": bool, "deep_by": ("same", "gpt", "claude"), "deep_gpt_model": str, "deep_claude_model": ("same", *claude_cli.MODELS), "deep_effort": ("low", "medium", "high"),
}


@app.post("/api/cfg")
def api_cfg(p: Patch) -> Dict[str, Any]:
    with route.MODE_LOCK:
        if "master_volume" in p.updates:
            v=p.updates["master_volume"]
            if type(v) is not int or not 0<=v<=100:return dict(ok=False,message="教练总音量范围为 0 到 100。")
            if len(p.updates)==1:
                # No queue reset, device reopen, login, or model change when moving the slider.
                if cfg.get("master_volume")!=v:
                    old=cfg.get("master_volume",100)
                    cfg["master_volume"]=v
                    if write_json(CFG_PATH,cfg) is False:
                        cfg["master_volume"]=old
                        return dict(ok=False,message="音量未保存，请检查配置文件。")
                return dict(ok=True,master_volume=v)
        # The legacy extension may send an obsolete engine ID with other valid settings.
        if 'tts_engine' in p.updates and p.updates['tts_engine'] not in route.MODES:
            p=Patch(updates={k:v for k,v in p.updates.items() if k not in route.CHOICES})
        for name,value in p.updates.items():
            if name in route.CHOICES and (value not in route.CHOICES[name] or type(value) is bool):
                return {"ok":False,"message":"语音选项不在本版列表中"}
        return _apply_cfg(p)


def _apply_cfg(p):
    if cfg.get("match_link") and (p.updates.get("auto_enabled") or p.updates.get("auto_watch_enabled")):
        return dict(ok=False,message="局内专用对话只在开局静默同步，阵亡不提问。")
    previous=cfg.get("tts_engine","caption")
    audio_keys=("char_id","preset","emotion_alpha","speed_factor",*route.CHOICES)
    old_audio=tuple(cfg.get(k) for k in audio_keys)
    watched=("answer_by","bridge_enabled","gpt_effort","gpt_model","claude_model","send_images","auto_no_images","variant")
    before=tuple(cfg[k] for k in watched)
    updates={}
    for k, v in p.updates.items():
        rule = ALLOWED.get(k)
        if rule is None or (isinstance(rule, tuple) and v not in rule):
            continue
        if k=="gpt_model" and (not isinstance(v,str) or (v!="auto" and not gpt_cli.MODEL.fullmatch(v))):
            return {"ok":False,"message":"无效的 GPT 模型名"}
        if k=="deep_gpt_model" and (not isinstance(v,str) or (v not in ("same","auto") and not gpt_cli.MODEL.fullmatch(v))):
            return {"ok":False,"message":"无效的 GPT 模型名"}
        if k in ("speed_factor","emotion_alpha"):
            if type(v) not in (float,int):continue
            lo,hi=(.8,1.25) if k=="speed_factor" else (.2,1.0)
            v=min(hi,max(lo,v))
        if k=="scale" and (type(v) not in (float,int) or not .1<float(v)<10):continue
        if k == "scale":
            v = min(1.6, max(0.8, float(v)))
        elif rule is bool:
            if not isinstance(v,bool):continue
        updates["auto_enabled" if k == "auto_watch_enabled" else k] = v
        if k == "auto_watch_enabled":  # 插件弹窗里的“自动更新”管的就是自动提问，关了要让人看见
            coach.banner("浏览器插件把自动提问" + ("打开了" if v else "关掉了，教练不会主动说话。可在设置里打开"), "ok" if v else "warn")
        log.log("设置", f"{k} 改成 {v}")
    new_role=updates.get("char_id",cfg["char_id"])
    role_change=new_role!=cfg["char_id"]
    if role_change:
        scopes=["game"]
        if cfg.get("chat_voice",{}).get("actor","follow")=="follow":
            scopes.extend(("chat","bound"))
        if not speech_access.clear(*scopes):
            return {"ok":False,"message":"未能撤销旧角色授权，未切换角色。"}
    with voice.cond:
        cfg.update(updates)
        if updates.get("room_subtitles") is False:voice.room_board.clear()
        if updates.get("talk_subtitles") is False and cfg["tts_engine"]!="caption":voice.board.clear()
        if old_audio!=tuple(cfg.get(k) for k in audio_keys):
            voice.hush()
            if voice.cache:voice.cache.clear()
            changed=previous!=cfg["tts_engine"]
            if changed or "cloud_model" in p.updates or "cloud_voice" in p.updates or role_change:
                voice.cloud.reset()
                voice.workshop.reset()
            if changed:
                voice.last={"at":"","ok":True,"ms":0,"text":"","error":""}
    if cfg.get("match_link") and (old_audio[0]!=cfg.get("char_id") or before!=tuple(cfg[k] for k in watched)):
        game_room.reset()
        deep.clear("局内对话配置变更")
        if old_audio[0]!=cfg.get("char_id"):bridge.clear("局内角色变更")
    if role_change and cfg.get("chat_voice",{}).get("actor","follow")=="follow":
        room_sound.session.reset()
    if old_audio!=tuple(cfg.get(k) for k in audio_keys) and (lounge.enabled or voice.desk_job or linked.owner):lounge.stop()
    if previous!=cfg["tts_engine"] and not voice.off:
        switch_engine(previous)
    if previous!=cfg["tts_engine"] or any(k in updates for k in ("cloud_model","cloud_voice")):
        restore_speech("game")
    after=tuple(cfg[k] for k in watched)
    if after!=before:
        bridge.clear("回答来源或模型已改变")
        voice.hush()
        coach.prompts=brain.PromptMaker(data)

    if "deep_enabled" in updates:
        game_room.timeline.reset()
        game_room.wait_target=game_room.event_note=""
    elif any(k in updates for k in match_chat.match_events.OPTIONS):
        game_room.filters_changed()
    if not deep.enabled():
        deep.clear("深度分析已关闭")
    elif any(k.startswith("deep_") for k in p.updates) and coach.playing:
        deep.hold, deep.error = 0.0, ""

    if not cfg.get("voice_enabled", True):
        voice.hush()
    if isinstance(p.updates.get("voice_enabled"),bool):
        key_update(time.monotonic(),"voice","副屏","语音已打开" if cfg["voice_enabled"] else "语音已关闭",True)
        log.log("按键","F8 · 副屏语音按钮",source="副屏")
    if "save_shots" in p.updates and not cfg.get("save_shots"):
        try:(DATA_DIR/"last_shot.jpg").unlink(missing_ok=True)
        except OSError:pass
    write_json(CFG_PATH, cfg)
    return {"ok": True}


@app.post("/api/capture/{mode}")
def api_capture(mode: str) -> Dict[str, Any]:
    action={"augment":"augment","full":"ask","voice":"voice"}.get(mode)
    if not action:return {"ok":False,"message":"未知操作"}
    return press(action)


@app.post("/api/aug/{i}/{j}")
def api_aug(i: int, j: int, revision: str = "") -> Dict[str, Any]:
    """玩家点一下，更正自己这次真正拿的是哪张。"""
    with lock:
        if 0 <= i < len(coach.aug_book) and 0 <= j < len(coach.aug_book[i]["cards"]):
            name = coach.aug_book[i]["cards"][j]["name"]
            row=coach.aug_book[i]
            if not revision or revision != row.get("revision"):
                return {"ok": False, "message": "牌面或选择已更新，请根据当前牌面重新确认。"}
            row["revision"] = uuid.uuid4().hex
            if row.get("sure") and row.get("took")==name:
                row.update(took="", sure=False, open=False)
                log.log("强化", f"取消确认：{row['clock']}")
            else:
                row.update(took=name, sure=True, open=False)
                log.log("强化", f"玩家确认：{row['clock']} 拿了 {name}")
            return {"ok": True}
    return {"ok": False}

def local_post(req,binary=False):
    h=req.headers
    return (h.get('origin')=='http://'+h.get('host','') and h.get('x-coach-voice')=='1' and
            h.get('content-type','').split(';')[0]==('application/octet-stream' if binary else 'application/json'))


def manage_keys(data):
    """A saved credential never grants permission to start a paid action."""
    if type(data) is not dict or data.get("action")=="status":
        return coach_keys.manage(data,lobby_blocked)
    slot=data.get("slot")
    with route.MODE_LOCK:
        if (linked.owner or linked.busy.locked()) and (data.get("action") in ("bind-target","unbind-target","bind-voice","unbind-voice")
                            or slot in ("minimax-chat","minimax-game","dashscope-game","dashscope-chat")):
            return dict(ok=False,message="请先断开绑定聊天，再更改角色、密钥或音色。")
        if data.get("action") in ("lookup-target","bind-target","unbind-target"):
            return coach_keys.conversation(data,room_audio.actor(cfg),lobby_blocked)
        if data.get("action") in ("lookup-voice","bind-voice","unbind-voice","chat-model"):
            chat=data.get("context")=="chat"
            actor=room_audio.actor(cfg) if chat else cfg.get("char_id")
            if not chat and cfg.get("cloud_model")!=data.get("model"):
                return dict(ok=False,message="模型已切换，请重新选择。")
            if data.get("action") not in ("lookup-voice","chat-model") and (voice.workshop.busy.locked() or
                    not chat and voice.cloud.account or chat and room_sound.session.account):
                return dict(ok=False,message="请先断开这一路云端授权并等待音色操作完成，再更改绑定。")
            result=coach_keys.profile(data,actor,lobby_blocked)
            if result.get("ok") and data.get("action") in ("bind-voice","unbind-voice"):
                scopes=[]
                if actor==cfg.get("char_id"):
                    scopes.append("game")
                if actor==room_audio.actor(cfg):
                    scopes.extend(("chat","bound"))
                provider=coach_keys.voice_slot(data["model"]).split("-")[0]
                old=speech_access.receipts()
                speech_access.clear(*(s for s in scopes if old.get(s,{}).get("slot","").startswith(provider+"-")))
                for session in (voice.cloud,room_sound.session):
                    active=session.account
                    if (active and active.model in route.cloud.MODELS and
                            coach_keys.voice_slot(active.model).startswith(provider+"-") and
                            ((session is voice.cloud and "game" in scopes) or
                             (session is room_sound.session and "chat" in scopes))):
                        session.reset()
            return result
        if slot=="minimax-game" and voice.workshop.busy.locked():
            return dict(ok=False,message="请等待本次音色操作完成再更换密钥。")
        if slot=="dashscope-asr" and voice_input.LOCK.locked():
            return dict(ok=False,message="请等待本次听写完成再更换密钥。")
        if slot=="minimax-admin" and minimax_billing._ONE.locked():
            return dict(ok=False,message="请等待本次查账完成再更换管理密钥。")
        reply=coach_keys.manage(data,lobby_blocked)
        if not reply.get("ok"):return reply
        if slot in voice_grants.CLOUD_SLOTS:
            speech_access.clear(*(s for s,r in speech_access.receipts().items() if r["slot"]==slot))
        if slot in ("minimax-game","dashscope-game"):
            with voice.cond:
                active=voice.cloud.account
                if active and coach_keys.voice_slot(active.model)==slot:
                    voice.hush()
                    voice.cloud.reset()
                    reply["message"]+=" 原云端授权已结束，请重新确认费用。"
                if slot=="minimax-game":voice.workshop.reset()
        if slot in voice_grants.CLOUD_SLOTS:
            with lounge.guard:
                active=room_sound.session.account
                if active and getattr(active,"slot",coach_keys.voice_slot(active.model,True))==slot:
                    lounge.cancel()
                    room_sound.session.reset()
                    reply["message"]+=" 原局外授权已结束，请重新确认费用。"
        return reply


@app.post("/api/coach-keys")
async def api_coach_keys(req: Request):
    def reply(data):
        return JSONResponse(data,headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})
    try:
        h=req.headers
        size=int(h.get("content-length","0"))
        if (not local_post(req) or req.url.query or not 1<=size<=2450 or
                h.get("x-coach-keys")!="windows-v1" or h.get("sec-fetch-site","same-origin")!="same-origin" or
                not re.fullmatch(r"(127\.0\.0\.1|localhost):\d+",h.get("host","")) or lobby_blocked()):
            raise ValueError()
        raw=await req.body()
        if len(raw)!=size:raise ValueError()
        body=json.loads(raw)
        return reply(await run_in_threadpool(manage_keys,body))
    except Exception:
        return reply(dict(ok=False,message="只能从本机教练在局外操作。请重新检查保存状态。"))


@app.post("/api/minimax-billing")
async def billing_lookup(req: Request):
    def reply(body):
        return JSONResponse(body,headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})
    try:
        if (not local_post(req) or lobby_blocked() or req.url.query
            or req.headers.get("x-coach-billing")!="manual"
            or not 1<=int(req.headers.get("content-length","0"))<=2500):
            raise ValueError()
        data=json.loads(await req.body())
    except (ValueError,TypeError,RecursionError):
        return reply({"ok":False,"message":"仅限本机局外手动查账。"})
    revision,selection=data.get("stored","") if isinstance(data,dict) else "",data.get("filter","") if isinstance(data,dict) else ""
    result=await run_in_threadpool(minimax_billing.query,data,lobby_blocked)
    if result.get("ok") and revision:
        await run_in_threadpool(usage_book.snapshot,result,revision,selection)
    return reply(result)


@app.post("/api/local-costs")
async def local_costs(req:Request):
    def reply(x):return JSONResponse(x,headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})
    try:
        if (not local_post(req) or req.url.query or lobby_blocked() or req.headers.get("x-coach-billing")!="local"
                or req.headers.get("sec-fetch-site","same-origin")!="same-origin"
                or not 1<=int(req.headers.get("content-length","0"))<=512):raise ValueError()
        data=json.loads(await req.body())
        if type(data) is not dict:raise ValueError()
        if data.get("action")=="clear" and (lounge.enabled or linked.owner or voice.cur or voice_input.LOCK.locked()
                or minimax_billing._ONE.locked() or voice.workshop.busy.locked()):
            return reply(dict(ok=False,message="请先关闭局外聊天，并等待当前语音和查账操作结束。"))
        return reply(await run_in_threadpool(usage_book.request,data))
    except Exception:return reply(dict(ok=False,message="请在局外从本机教练查看分账。"))


@app.post("/api/account-action")
async def account_action(req: Request):
    def reply(data):
        return JSONResponse(data,headers={"Cache-Control":"no-store"})
    try:
        if not local_post(req) or lobby_blocked() or not 1<=int(req.headers.get("content-length","0"))<=200:
            raise ValueError()
        data=json.loads(await req.body())
    except (ValueError,TypeError,RecursionError):
        return reply({"ok":False,"message":"仅限本机局外操作"})
    return reply(await run_in_threadpool(coach_accounts.dispatch,data,lobby_blocked))


def update_hard_skill(obj):
    error=dict(ok=False,message="这局或技能已变化，请重新打开难点面板。")
    if not isinstance(obj,dict) or set(obj)!={"session","id","slot","enabled"}:return error
    cid,slot,on=obj["id"],obj["slot"],obj["enabled"]
    if type(cid) is not str or slot not in ("Q","W","E","R") or type(on) is not bool:return error
    with lock:
        snap=coach.state
        if (not snap or not coach.playing or coach.practice.token!=obj["session"] or coach.practice.match!=snap.get("sig")
                or sum(p.get("id")==cid for p in snap["enemies"])!=1 or cid not in data.champs):return error
        old=cfg.get("hard_skills",{})
        marks=dict(old)
        slots=set(marks.get(cid,[]))
        if on:slots.add(slot)
        else:slots.discard(slot)
        if slots:marks[cid]=[k for k in "QWER" if k in slots]
        else:marks.pop(cid,None)
        cfg["hard_skills"]=marks
        if not write_json(CFG_PATH,cfg):
            cfg["hard_skills"]=old
            return dict(ok=False,message="难点未保存。请检查教练配置目录。")
        if (on and slot not in old.get(cid,[]) and cfg.get("voice_enabled",True)
                and cfg.get("enemy_alerts",True) and not snap["me"].get("dead")):
            coach.practice.drill=(cid,slot,snap["t"],"练一下，防")
        return dict(ok=True,focus=coach.update_focus(snap))

@app.post("/api/hard-skill")
async def api_hard_skill(req:Request):
    try:
        if (not local_post(req) or req.url.query or req.headers.get("sec-fetch-site","same-origin")!="same-origin"
                or not 1<=int(req.headers.get("content-length",0))<=512):raise ValueError()
        return update_hard_skill(json.loads(await req.body()))
    except Exception:return dict(ok=False,message="难点操作失败，请重新打开本局的难点面板。")

@app.post("/api/room-models")
async def api_room_models(req:Request):
    """Explicit model catalog read or local settings update. No chat ID accepted."""
    def done(**values):return JSONResponse(values,headers={"Cache-Control":"no-store"})
    try:
        if (not local_post(req) or req.url.query or req.headers.get("sec-fetch-site","same-origin")!="same-origin"
                or not 1<=int(req.headers.get("content-length",0))<=512):raise ValueError()
        obj=json.loads(await req.body())
        if type(obj) is not dict:raise ValueError()
        if obj=={"action":"catalog"}:
            rows=await run_in_threadpool(conversation_link.list_gpt_models,lambda:not stop.is_set())
            return done(ok=True,models=rows)
        if set(obj)!={"action","room","model","effort"} or obj["action"]!="save":raise ValueError()
        with route.MODE_LOCK:
            key=obj["room"]+"_gpt"
            choice=conversation_link.selected_model(obj["room"],obj["model"],obj["effort"],
                                                     images=cfg.get("send_images","game")!="never")
            prior=cfg.get(key,{})
            cfg[key]=choice
            if write_json(CFG_PATH,cfg) is False:
                cfg[key]=prior
                return done(ok=False,message="模型设置未保存，原选项不变。请核对配置目录。")
        return done(ok=True,choice=choice)
    except conversation_link.RelayError as exc:return done(ok=False,message=str(exc))
    except Exception:return done(ok=False,message="未能读取或保存 GPT 模型。请核对当前账号和本机连接。")


@app.post("/api/conversation")
async def api_conversation(req:Request):
    def reply(body):return JSONResponse(body,headers={"Cache-Control":"no-store"})
    if not local_post(req) or lobby_blocked():return reply({"ok":False,"message":"仅允许局外本机操作"})
    try:
        if not 1<=int(req.headers.get("content-length",0))<=8192:raise ValueError()
        data=json.loads(await req.body())
        if not isinstance(data,dict):raise ValueError()
        touch_client()
        task=data.get("action")
        if task in ("bound-plan","bound-role","bound-begin","bound-send","bound-end","bound-stop"):
            if req.url.query or req.headers.get("sec-fetch-site","same-origin")!="same-origin":raise ValueError()
            if task=="bound-plan":return reply(await run_in_threadpool(linked.plan,data.get("actor")))
            if task=="bound-role":return reply(await run_in_threadpool(linked.prepare_role,data))
            if task=="bound-begin":return reply(await run_in_threadpool(linked.begin,data))
            return reply(await run_in_threadpool(linked.request,data))
        if linked.owner and task in ("say","send"):return reply({"ok":False,"message":"请先断开绑定对话。"})
        if task=="cancel":
            if not linked.owner:stop_desk()
            return reply({"ok":True})
        if task=="say":
            text=data.get("text")
            if (not isinstance(text,str) or not 1<=len(text)<=115 or conversation_link.PRIVATE.search(text)
                    or data.get("read") is not True):raise ValueError()
            with room_sound.guard:
                state=room_sound.view(cfg,voice)
                if state["active"] and data.get("sendVoice") is not True:
                    return reply({"ok":False,"message":"请单独确认要交给云端语音的文字"})
                cancel_chat(voice.desk_job)
                voice.desk_job="desk-"+uuid.uuid4().hex
                accepted=room_sound.request(cfg,voice,text,voice.desk_job)
                return reply({"ok":accepted,"message":room_sound.hint or ("朗读已排入" if accepted else "未朗读，请检查局外输出设置")})
        epoch=voice.input_stop
        def active():return not lobby_blocked() and voice.input_stop==epoch
        if task in ("new-codex","check-codex","keep-codex","wait-codex","release-codex"):
            if req.url.query or req.headers.get("sec-fetch-site","same-origin")!="same-origin":raise ValueError()
            def idle_setup():
                return (active() and not game_room.busy.locked() and not linked.busy.locked() and not linked.owner
                        and not lounge.enabled and not lounge.busy and not conversation_link.DETAIL.locked())
            if not idle_setup():raise conversation_link.NotSent("请先结束正在使用的聊天并等待本次分析结束，未发送。")
            if task=="wait-codex":
                import asyncio
                cancelled=threading.Event()
                original=cfg.get("char_id")
                def current():
                    return (not cancelled.is_set() and not stop.is_set() and cfg.get("char_id")==original and idle_setup())
                async def disconnect():
                    while not cancelled.is_set():
                        if await req.is_disconnected():
                            cancelled.set()
                            return
                        await asyncio.sleep(.15)
                watcher=asyncio.create_task(disconnect())
                try:
                    return reply(await run_in_threadpool(conversation_link.prepare_session,data,current))
                finally:
                    cancelled.set()
                    watcher.cancel()
            return reply(await run_in_threadpool(conversation_link.prepare_session,data,idle_setup))
        if task=="probe":
            return reply(await run_in_threadpool(conversation_link.probe,data,active))
        if task!="send":raise ValueError()
        result=await run_in_threadpool(conversation_link.send,data,active,**conversation_link.preference(cfg,"lobby"))
        if not active():return reply({"ok":False,"message":"已停止等待，发送状态请在目标对话核对"})
        return reply(result)
    except conversation_link.RelayError as e:return reply({"ok":False,"message":str(e)})
    except Exception:return reply({"ok":False,"message":"无法确认状态。请在原对话查看。"})


def _match_request(req,limit,binary=False):
    h=req.headers
    size=int(h.get("content-length",0))
    if (req.url.query or not local_post(req,binary)
            or h.get("sec-fetch-site","same-origin")!="same-origin" or not 2<=size<=limit
            or not re.fullmatch(r"(127\.0\.0\.1|localhost):\d+",h.get("host",""))):
        raise ValueError()
    return size


def _match_reply(**data):
    return JSONResponse(data,headers={"Cache-Control":"no-store"})


@app.post("/api/event-rules")
async def api_event_rules(req:Request):
    """Read/write only through an explicit same-origin action. Never echo preferences in diagnostics."""
    try:
        size=_match_request(req,10000)
        raw=await req.body()
        if len(raw)!=size:raise ValueError()
        obj=json.loads(raw)
        if not isinstance(obj,dict):raise ValueError()
        with route.MODE_LOCK:
            current=cfg.get("event_rules",{})
            rev=match_chat.digest(current)
            if obj=={"action":"read"}:return _match_reply(ok=True,rules=current,revision=rev)
            if set(obj)!={"action","revision","rules"} or obj["action"]!="save":raise ValueError()
            if obj["revision"]!=rev:return _match_reply(ok=False,message="另一个窗口修改了事件条件，请重新打开。")
            value=match_chat.match_events.check_rules(obj["rules"])
            if current!=value:
                if not write_json(CFG_PATH,dict(cfg,event_rules=value)):
                    return _match_reply(ok=False,message="未写入本机设置，已保留原条件。")
                cfg["event_rules"]=value
                game_room.filters_changed()
        return _match_reply(ok=True,custom=list(value))
    except (ValueError,TypeError,KeyError,UnicodeError):
        return _match_reply(ok=False,message="请填写简短的事件名称和分析重点，勿填密钥、链接或个人资料。")


@app.post("/api/deep/reading")
async def api_deep_read(req:Request):
    try:
        size=_match_request(req,800)
        raw=await req.body()
        if len(raw)!=size:raise ValueError()
        obj=json.loads(raw)
        fields={"stop":{"action"},"preview":{"action","rid","section"},
                "play":{"action","rid","section","revision","confirm","cost"}}
        if not isinstance(obj,dict) or set(obj)!=fields[obj["action"]]:raise ValueError()
        touch_client()
        return _match_reply(**await run_in_threadpool(review_audio.control,obj))
    except conversation_link.RelayError as e:return _match_reply(ok=False,message=str(e))
    except Exception:return _match_reply(ok=False,message="无法核实局外朗读请求。")


@app.post("/api/game-chat")
async def api_game_chat(req:Request):
    try:
        size=_match_request(req,6500)
        raw=await req.body()
        if len(raw)!=size:raise ValueError()
        d=json.loads(raw)
        extras={"plan":set(),"bind":{"provider","target","revision","alias"},"unbind":{"revision","checked"},
                "disable":{"checked"},"activate":{"provider","target","revision","cardRev","template","suffix",
                       "policy","hideAuto","idle","consent","operation","checked"},
                "talk":{"session","confirmSend","text"},"cancel":{"session"},"analysis":{"session"}}
        if not isinstance(d,dict) or set(d)!=extras[d["action"]]|{"action","actor"}:raise ValueError()
        if d["action"]=="analysis":fn=game_room.manual_detail
        elif d["action"] in ("talk","cancel"):fn=game_room.talk
        else:
            if lobby_blocked():raise conversation_link.RelayError("请在局外管理专用对话。")
            fn=game_room.manage
        return _match_reply(**await run_in_threadpool(fn,d))
    except conversation_link.RelayError as e:return _match_reply(ok=False,message=str(e))
    except Exception:return _match_reply(ok=False,message="局内请求未能核实，请检查本机版本和原对话，避免重复发送。")


@app.post("/api/game-chat/dictate")
async def api_match_dictate(req:Request):
    try:
        ticket=voice.input_stop
        size=_match_request(req,voice_input.MAX+4100,True)
        raw=await req.body()
        if len(raw)!=size:raise ValueError()
        d,wav=workshop.decode_body(raw)
        if set(d)!={"mode","session","digest"} or d["mode"]!="windows":raise ValueError()
        session=d.pop("session")
        def active():
            return bool(session and session==game_room.session_id() and game_room.ready()
                        and coach.miss<8 and ticket==voice.input_stop and not stop.is_set())
        if not active():raise ValueError()
        result=await run_in_threadpool(voice_input.convert,wav,d,active)
        if not active():raise ValueError()
        return _match_reply(**result)
    except voice_input.InputError as e:return _match_reply(ok=False,message=str(e))
    except Exception:return _match_reply(ok=False,message="仅支持本场对局的 Windows 本机听写，未发送。")


@app.post("/api/voice/dictation-test")
async def api_dictation_test(req: Request):
    def reply(body):return JSONResponse(body,headers={"Cache-Control":"no-store"})
    ticket=voice.input_stop
    try:
        if (not local_post(req) or lobby_blocked() or req.url.query or
            not re.fullmatch(r"(127\.0\.0\.1|localhost):\d+",req.headers.get("host","")) or
            not 1<=int(req.headers.get("content-length",0))<=60 or
            json.loads(await req.body())!={"mode":"windows","action":"self-test"}):raise ValueError()
        return reply(await run_in_threadpool(voice_input.selftest,lambda:not lobby_blocked() and ticket==voice.input_stop))
    except voice_input.InputError as exc:return reply({"ok":False,"message":str(exc)})
    except Exception:return reply({"ok":False,"message":"请在本机局外测试 Windows 中文识别。"})


@app.post("/api/voice/dictate")
async def api_voice_input(req: Request):
    def reply(body):return JSONResponse(body,headers={"Cache-Control":"no-store"})
    if not local_post(req,True) or lobby_blocked():
        return reply({"ok":False,"message":"仅限局外、本机主动录音"})
    ticket=voice.input_stop
    try:
        size=int(req.headers.get('content-length',0))
        if not 4<=size<=voice_input.MAX+4100:raise ValueError()
        raw=await req.body()
        if size!=len(raw):raise ValueError()
        data,wav=workshop.decode_body(raw)
        def active():return not lobby_blocked() and ticket==voice.input_stop
        if data.get("mode")=="qwen" and "stored" in data:
            if data.get("send") is not True or data.get("cost") is not True or data.get("model")!=voice_input.MODEL or not active():
                raise voice_input.InputError("请先确认本次听写和费用。")
            data["key"]=await run_in_threadpool(coach_keys.resolve,data,"dashscope-asr")
        data.pop("_meter",None)
        if data.get("mode")=="qwen":
            group=linked.bill_for_chat() or (getattr(lounge,"receipt",None) if lounge.enabled else None) or "desk"
            data["_meter"]=usage_book.attempt(group,voice_input.MODEL)
        return reply(await run_in_threadpool(voice_input.convert,wav,data,active))
    except (voice_input.InputError,coach_keys.Unavailable) as e:return reply({"ok":False,"message":str(e)})
    except Exception:return reply({"ok":False,"message":"语音输入无效，未继续"})


@app.post("/api/voice/clips")
async def api_clips(req: Request):
    def reply(body):return JSONResponse(body,headers={"Cache-Control":"no-store"})
    try:
        if not local_post(req) or not 2<=int(req.headers.get('content-length',0))<=512:raise ValueError()
        body=json.loads(await req.body())
        if not isinstance(body,dict):raise ValueError()
        op=body.get('action')
        if op=="toggle" and type(body.get('on')) is bool:
            voice.clips.toggle(body['on'])
            return reply({"ok":True,"clips":voice.clips.status()})
        if op=='export':
            wav=voice.clips.export(body.get("id"))
            if not wav:return reply({"ok":False,"message":"这段缓存已过期或被清除。"})
            from fastapi.responses import Response
            return Response(wav,media_type="audio/wav",headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})
    except (ValueError,TypeError):pass
    return reply({"ok":False,"message":"请从本机声音工具操作"})


@app.post("/api/voice/output")
async def api_output(req: Request) -> Dict[str,Any]:
    if (req.headers.get('origin')!='http://'+req.headers.get('host','') or req.headers.get('x-coach-voice')!='1'
            or not req.headers.get('content-type','').startswith('application/json')):
        return {"ok":False,"message":"请从本机的语音设置选择输出"}
    try:
        raw=await req.body()
        body=json.loads(raw) if len(raw)<=1024 else None
    except (TypeError,ValueError):
        body=None
    if not isinstance(body,dict):
        return {"ok":False,"message":"无效的设备选择"}
    with route.MODE_LOCK:
        if body.get("action")=="refresh":
            return {"ok":True,"output":voice.outputs.current(cfg['audio_output'],True)}
        key=body.get('key')
        if not route.device.valid(key):return {"ok":False,"message":"请选择列表中的输出设备"}
        result=voice.outputs.current(key,True)
        if key!=route.device.NONE and not result['ready']:
            return {"ok":False,"message":"该设备已断开，未更改输出"}
        if key!=cfg.get("audio_output"):
            with voice.cond:
                voice.hush()
                cfg['audio_output']=key
                voice.last=dict(at='',ok=True,ms=0,text='',error='')
                if voice.cache:voice.cache.clear()
            write_json(CFG_PATH,cfg)
        return {"ok":True,"message":result['message'] if key!=route.device.NONE else "已暂停所有声音输出"}


@app.post("/api/voice/cloud")
async def api_cloud(req: Request) -> Dict[str,Any]:
    # This route never uses Pydantic request validation that could echo key fields.
    if req.headers.get('origin')!='http://'+req.headers.get('host','') or req.headers.get('x-coach-voice')!='1':
        return {"ok":False,"message":"请从本机的语音设置操作"}
    if not req.headers.get("content-type","").startswith("application/json"):
        return {"ok":False,"message":"设置格式不符"}
    try:
        raw=await req.body()
        body=json.loads(raw) if len(raw)<=4096 else None
    except (TypeError,ValueError):
        body=None
    if not isinstance(body,dict):
        return {"ok":False,"message":"请重新填写云端设置"}
    if body.get("action")=="forget-all":
        with route.MODE_LOCK,lounge.guard:
            voice.hush()
            voice.cloud.reset()
            voice.workshop.reset()
            room_sound.session.reset()
            linked.session.reset()
            if not speech_access.clear(*voice_grants.SCOPES):
                return {"ok":False,"message":"本次已停，未能保存撤销状态，请检查存储。"}
            return {"ok":True,"message":"普通播报授权已全部撤销。保留密钥、角色和对话绑定。"}
    with route.MODE_LOCK,voice.cond:
        if body.get('action')=='disable':
            voice.hush()
            voice.cloud.reset()
            voice.workshop.reset()
            if getattr(linked.session.account,"grant",None)=="game":
                linked.session.reset()
            if not speech_access.clear("game"):
                return {"ok":False,"message":"本次已停，未能保存撤销状态，请检查存储。"}
            return {"ok":True,"message":"已撤销教练播报授权，保留密钥和音色。"}
        if coach.playing or coach.lcu["phase"] in {"InProgress","GameStart","Reconnect"}:
            return {"ok":False,"message":"请先在局外确认云端授予范围和费用"}
        if voice.off or stop.is_set() or cfg['tts_engine']!='cloud':
            return {"ok":False,"message":"请先选择云端角色模式"}
        if body.get("actor",cfg.get("char_id"))!=cfg.get("char_id"):
            return {"ok":False,"message":"角色已变化，请重新核对音色。"}
        if body.get("accept") is not True or body.get("model")!=cfg["cloud_model"] or body.get("preset")!=cfg['cloud_voice']:
            return {"ok":False,"message":"模型或音色已变化，请核对费用后重试"}
        if not all(type(body.get(k,'')) is str for k in ('key','voice','space')):
            return {"ok":False,"message":"请检查填写内容"}
        if cfg['cloud_model'] in workshop.MODELS and cfg['cloud_voice']=='custom' and body.get('acceptFirstUse') is not True:
            return {"ok":False,"message":workshop.FEE+"。请单独确认"}
        if voice.workshop.busy.locked():
            return {"ok":False,"message":"请等复刻试听返回后再启用"}
        try:
            slot=coach_keys.voice_slot(cfg["cloud_model"])
            secret=coach_keys.resolve(body,slot)
            account=route.cloud.Account(cfg,secret,body.get('voice',''),body.get('space',''))
            account.slot=slot
            remembered=speech_access.save("game",cfg["char_id"],body,account,slot)
        except (route.cloud.CloudError,coach_keys.Unavailable,voice_grants.ConsentError) as e:
            return {"ok":False,"message":str(e)}
        voice.hush()
        if getattr(linked.session.account,"grant",None)=="game":
            linked.session.reset()
        voice.cloud.enable(account)
        return {"ok":True,"remembered":remembered,"message":(
            "已记住云端授权，换角色或撤销前有效。播报时按量计费。" if remembered else
            "仅本次启用，首次播报或试听时才会请求服务。")}


def workshop_ready():
    return (not lobby_blocked() and not voice.off and
            coach.lcu["phase"] not in {"InProgress","GameStart","Reconnect"} and
            cfg["tts_engine"]=="cloud" and cfg["cloud_voice"]=="custom" and
            cfg["cloud_model"] in workshop.MODELS and voice.cloud.account is None)


def workshop_run(data,wav):
    model=cfg["cloud_model"]
    ticket=voice.workshop.generation
    def current():
        return workshop_ready() and model==cfg["cloud_model"] and ticket==voice.workshop.generation
    if not current() or data.get("model")!=model:raise workshop.CloudError(workshop.NOT_AUTH)
    action=data.get("action")
    if "stored" in data and action in ("list","clone"):
        if (action=="list" and data.get("read") is not True or
                action=="clone" and (data.get("rights") is not True or data.get("cost") is not True)):
            raise workshop.CloudError(workshop.NOT_AUTH)
        try:data["key"]=coach_keys.resolve(data,"minimax-game")
        except coach_keys.Unavailable as e:raise workshop.CloudError(str(e)) from None
    if action=="list" and not wav:
        return workshop.catalogue(data)
    if action=="clone":
        cache_id=voice.clips.start()
        data["_meter"]=usage_book.attempt("clone",model,workshop.SAMPLE)
        result=voice.workshop.create(data,wav,current)
        if result.get('playable') and cache_id is not None and current():
            hz,pcm=voice.workshop.sample()
            voice.clips.finish(cache_id,hz,pcm,'复刻试听')
        return result
    if action=="preview" and not wav:
        if cfg.get("master_volume",100)==0:raise workshop.CloudError("教练总音量为 0，请先调高。")
        if not cfg.get("voice_enabled"):raise workshop.CloudError("请先按 F8 解除静音")
        if not voice.preview_lock.acquire(False):raise workshop.CloudError("请等当前试听结束")
        try:
            epoch=voice.mute_epoch
            def cancel():
                return not current() or epoch!=voice.mute_epoch or not cfg.get("voice_enabled") or bool(voice.cur or voice.queue)
            if cancel():raise workshop.CloudError("教练忙，请稍后再试")
            hz,pcm=voice.workshop.sample()
            try:factory=voice.outputs.bind(cfg["audio_output"],cancel)
            except route.device.DeviceError as e:raise workshop.CloudError(str(e)) from None
            res=route.coach_audio.play_clip(hz,pcm,cancel,None,factory)
            if cancel() or not res['ok']:raise workshop.CloudError("试听已停止，请检查输出设备")
            return {"ok":True,"message":"本机缓存播放完成，未再次请求合成"}
        finally:
            voice.preview_lock.release()
    raise workshop.CloudError("操作未识别")


@app.post("/api/voice/workshop")
async def api_workshop(req: Request):
    h=req.headers
    def reply(data):
        return JSONResponse(data,headers={"Cache-Control":"no-store"})
    if (h.get("origin")!="http://"+h.get("host","") or h.get("x-coach-voice")!="1"
            or h.get("content-type")!="application/octet-stream" or not workshop_ready()):
        return reply({"ok":False,"message":"仅在本机设置、局外、未启用云端的 MiniMax 自定义音色页提供此功能"})
    try:
        length=int(h.get("content-length","0"))
        if not 4<=length<=workshop.MAX_BYTES+4100:raise workshop.CloudError("请先检查文件大小")
        raw=await req.body()
        if len(raw)!=length:raise workshop.CloudError("上传未完成")
        data,wav=workshop.decode_body(raw)
        return reply(await run_in_threadpool(workshop_run,data,wav))
    except workshop.CloudError as e:
        return reply({"ok":False,"message":str(e)})
    except Exception:
        return reply({"ok":False,"message":"请求未能确认。若已提交，请先检查平台记录，避免重复付费。"})


@app.post("/api/voice/preview")
def api_voice_preview(options: Optional[VoicePreview] = None) -> Dict[str,Any]:
    requested = options.mood if options else "proud"
    if requested not in {"natural", "proud", "playful", "excited", "urgent", "gentle", "calm"}:
        return {"ok":False, "message":"请选择列表里的试听语气"}
    if voice.off:return {"ok":False,"message":"静音自检模式不播放声音"}
    if coach.playing or coach.lcu["phase"] in {"InProgress","GameStart","Reconnect"}:
        return {"ok":False,"message":"请在对局外试听，避免盖过实战提醒"}
    if not cfg.get("voice_enabled",True):return {"ok":False,"message":"当前已静音，请按 F8 开启语音后再试"}
    if not voice.preview_lock.acquire(False):
        return {"ok":False,"message":"正在试听，请稍候"}
    try:
        preview_epoch=voice.mute_epoch
        output=voice.outputs.current(cfg["audio_output"],True)
        if not output['ready'] and not route.can_caption(voice,cfg):return {"ok":False,"message":output['message']}
        if cfg['tts_engine']=='indextts25':
            if not base.index_ready():return {"ok":False,"message":"语音服务尚未就绪，请启动引擎并等待预热完成"}
            cid=cfg.get("char_id","gemini")
            label=base.CHAR_MAP[cid]["name"]+" · "+cfg.get("preset","A")
            wav,_=base.get_active_ref()
            if not Path(wav).is_file():return {"ok":False,"message":"这组参考音缺失，请换一组"}
            line="等他交完控制，这波就轮到我们出手了。"
        else:
            label=route.profile(cfg)
            line="先别追，等队友。没关系，下波我们一起打。"


        with voice.cond:
            if preview_epoch!=voice.mute_epoch:return {"ok":False,"message":"语音设置刚刚变化，请重新试听"}
            if voice.cur or voice.queue or coach.playing:return {"ok":False,"message":"播报忙，请稍后再试听"}
            epoch=voice.mute_epoch
            previous=voice.last
            if not voice.say(line,3,"试听",mood=requested,force=True):return {"ok":False,"message":"未能添加试听"}
        until=time.monotonic()+30
        while not stop.wait(.08) and time.monotonic()<until:
            if coach.playing or voice.mute_epoch!=epoch:return {"ok":False,"message":"试听已停止"}
            if voice.last is not previous and voice.last.get("text")==line:
                v=voice.last
                if not v.get("ok"):return {"ok":False,"message":v.get("error") or "试听失败"}
                who=v.get("label") or label
                hint=(" · 已用字幕，"+v["fallback"]) if v.get("fallback") else ""
                if v.get("text_only"):return {"ok":True,"message":who+" · 字幕已显示"+hint}
                return {"ok":True,"message":who+" · "+("本机重听" if v.get("cached") else "播放完成")+" · 首块写入 "+str(v["ms"])+" 毫秒"+hint}
            if not voice.cur and not voice.queue:return {"ok":False,"message":"试听已停止，未收到音频播放结果"}
        return {"ok":False,"message":"试听超时，请查看语音日志"}
    finally:
        voice.preview_lock.release()


@app.post("/api/speak/replay")
def api_replay(s: Say) -> Dict[str, Any]:
    if not cfg.get("voice_enabled",True):return {"ok":False,"message":"当前已静音"}
    return {"ok": voice.say(s.text, 3, "重播", force=True, limit=160)}


@app.post("/api/speak/stop")
def api_hush() -> Dict[str, Any]:
    if lounge.enabled:lounge.request({"action":"quiet"})
    if linked.owner:
        with lounge.guard:linked.interrupt()
    voice.hush()
    return {"ok": True}


@app.post("/api/engine/start")
def api_engine() -> Dict[str, Any]:
    return start_engine()




@app.post("/api/bridge/test")
def api_test() -> Dict[str, Any]:
    return coach.ask("test")


@app.post("/api/gpt/test")
def api_gpt_test() -> Dict[str,Any]:
    if coach.playing or bridge.cur or bridge.pending:
        return {"ok":False,"message":"请在对局外、教练空闲时测试"}
    return gpt.test()


@app.post("/api/deep")
def api_deep() -> Dict[str, Any]:
    """副屏上的「现在分析」。对局里写当前局面，刚打完时写赛后复盘。"""
    if cfg.get("match_link"):return {"ok":False,"message":"请从本局「发到局外分析」按钮提交。"}
    return deep.start("manual" if coach.playing else "recap")


@app.get("/api/deep/list")
def api_deep_list() -> Dict[str, Any]:
    return {"rows": deep.shelf.list()}


@app.get("/api/deep/item/{rid}")
def api_deep_item(rid: str) -> Dict[str, Any]:
    r = deep.shelf.get(rid)
    return {"ok": bool(r), "row": r}


# ---- 日志和自检
def checks() -> List[Dict[str, str]]:
    b, tm = bridge.snapshot(), log.timing()
    h = b["health"]
    row = lambda n, lv, d: {"name": n, "level": lv, "detail": d}
    engine_status=route.status(voice,cfg,base.release_info())
    detail=engine_status['label']+' · '+(engine_status['cloud_note'] or ('无法显示浮窗，字幕仍在副屏' if engine_status['subtitle']['error'] else '') or ('已就绪' if engine_ok() else '待初始化'))
    out = [row("语音引擎", "ok" if engine_ok() else "warn", detail),
           row("本地模型", "warn" if engine_status['release']['state'] in ('unconfirmed','external','releasing') else 'ok',engine_status['release']['message']),
           row("音频输出","ok" if engine_status["output"]["ready"] else "warn",engine_status["output"]["message"]),
           row("最近一句话", "ok" if voice.last["ok"] else "bad", (f"{voice.last['at']} 开口用了 {voice.last['ms']} 毫秒" if voice.last["ok"] and voice.last["at"] else voice.last["error"]) or "还没有说过话")]
    c = b["claude"]
    if c["on"]:
        out.append(row("Claude Code", "ok" if c["ready"] else "bad" if c["login"] is False else "warn", c["text"]))
    if b["gpt"]["on"]:
        ai=b["gpt"]
        out.append(row("GPT · ChatGPT","ok" if ai["ready"] else "bad" if ai["login"] is False else "warn",ai["text"]))
    st, words = deep.status()
    out.append(row("深度分析", "bad" if st == "error" else "warn" if st == "saving" else "ok", words))
    out.append(row("提问耗时", "ok" if (tm["voice"] or 0) < 12 else "warn", f"最近 {tm['n']} 次，从触发到拿到第一句话中位 {tm['voice']} 秒，整条 {tm['full']} 秒" if tm["voice"] else "还没有数据"))
    out.append(row("对局接口", "ok" if coach.state else "warn", f"对局中 {coach.state['clock']}" if coach.state else "现在不在对局里"))
    out.append(row("游戏数据","ok" if coach.state else "warn",coach.lcu["error"] or "Live Client Data API · 仅对局内可用"))
    return out


@app.get("/api/logs")
def api_logs(cat: str = "", level: str = "") -> Dict[str, Any]:
    with log.lock:
        jobs = [log.job_row(j) for j in list(log.jobs.values())[-30:]][::-1]
        speech = list(log.speech[-60:])[::-1]
    return {"rows": log.view(cat, level, 200), "jobs": jobs, "speech": speech, "timing": log.timing(), "variants": coach.picker.table(), "variant_now": auto_variant(),
            "variant_mode": cfg.get("variant"), "checks": checks(), "file": log.path().name, "reports": [p.name for p in sorted(log.reports.glob("*.md"))[-12:]][::-1]}


@app.get("/api/report/{name}")
def api_report_file(name: str) -> Response:
    p = log.reports / Path(name).name
    return Response(p.read_text(encoding="utf-8") if p.is_file() and p.suffix == ".md" else "没有这份报告", media_type="text/plain; charset=utf-8")


@app.get("/api/diag.zip")
def api_diag() -> Response:
    extra = {"ver": VERSION, "python": sys.version, "checks": checks(), "timing": log.timing(200), "variants": coach.picker.table(), "cfg": {k: v for k, v in cfg.items() if k not in ("know","claude_exe","match_pins","event_rules")}, "bridge": bridge.snapshot(), "phase": coach.lcu["phase"]}
    return Response(log.bundle(extra), media_type="application/zip", headers={"Content-Disposition": f"attachment; filename=coach_diag_{time.strftime('%Y%m%d_%H%M')}.zip"})


@app.get("/icon/{kind}/{name}")
def api_icon(kind: str, name: str) -> Response:
    """官方图标，第一次用时下载，之后读本地。没有网时界面显示文字。"""
    if kind not in ("champion", "item", "spell", "passive") or not re.fullmatch(r"[\w.\-]+\.png", name):
        return Response(status_code=404)
    p = CACHE_DIR / f"{kind}_{name}"
    if not p.is_file():
        try:
            r = requests.get(f"https://ddragon.leagueoflegends.com/cdn/{data.version}/img/{kind}/{name}", timeout=6, allow_redirects=False)
            if r.status_code != 200 or not r.content.startswith(b"\x89PNG"):
                return Response(status_code=404)
            p.write_bytes(r.content)
        except (requests.RequestException, OSError):
            return Response(status_code=404)
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "max-age=604800"})


@app.post("/api/app/shutdown")
def api_shutdown(req: Request, b: Optional[Bye] = None) -> Dict[str, Any]:
    """启动文件可以直接请教练退出；从网页来的要对得上版本，免得留在屏幕上的旧窗口把新教练关掉。"""
    page_ver = b.ver if b else ""
    if req.headers.get("origin") and page_ver != VERSION:
        log.log("程序", f"旧窗口点了关闭，没有照做：{page_ver or '没写版本'}", "WARN")
        return {"ok": False, "message": "这是旧窗口，直接关掉窗口就行"}
    log.log("程序", "收到关闭：" + ("在副屏上点的" if page_ver else "新启动的教练来接手"))

    def bye() -> None:
        time.sleep(0.3)
        stop.set()
        try:
            conversation_link.release_retained()
            gpt.close()
            gpt_deep.close()
            coach.finish(quiet=True)
            log.log("程序", "关闭")
            close_speech()

            if not voice.off:
                close_windows()
        finally:
            os._exit(0)
    threading.Thread(target=bye, daemon=True).start()
    return {"ok": True, "message": "正在关闭"}


# ================================================================ 启动
def switch_engine(previous):
    global _engine_t
    _engine_t=-9.
    if previous=='indextts25':
        base.detach_index()
    if cfg["tts_engine"]=='indextts25':
        if not voice.off: start_engine()
    # The alert is generated as a short PCM effect. No resident voice model.


def close_speech():
    game_room.reset()
    with route.MODE_LOCK:
        lounge.stop()
        voice.hush()
        voice.cloud.reset()
        voice.workshop.reset()
        voice.clips.toggle(False)
        if not voice.off:
            base.stop_local_tts_server()


def start_engine() -> Dict[str, Any]:
    global _engine_t
    with route.MODE_LOCK:
        if voice.off or stop.is_set():
            return {"ok":False,"message":"静音自检或正在关闭，未启动语音"}
        mode=cfg.get('tts_engine')
        if mode=="indextts25":
            _engine_t=-9.
            r=base.ensure_indextts_server()
            log.log("语音",r["message"],"INFO" if r["ok"] else "ERROR")
            return r
        if room_sound.borrowed:return {"ok":True,"message":"本地模型由局外聊天使用。关闭聊天后再检查。"}
        if base.release_info()["state"] in ("shared","external","unconfirmed") or base.has_index_clients():
            base.detach_index()
        return {"ok":True,"ready":True,"owned":False,"message":"字幕和短提示音已就绪，不占用本地语音模型。未发送云端请求。"}


def close_windows():
    # User-owned browser tabs and other installations are never closed.
    pass


def main():
    ap=argparse.ArgumentParser(description="Hex Coach for Windows")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--quiet", action="store_true", help="No capture, game, audio, hotkeys or model workers")
    a = ap.parse_args()
    if not a.quiet:
        log.hook_crashes()
        usage_book.STORE=usage_book.Book(DATA_DIR/"local-speech-costs.sqlite3")
    load_cfg()
    if not 1024<=a.port<=65535:ap.error("Invalid local port")
    if port_open(a.port,.2):raise SystemExit("Port busy / 端口已占用。请检查是否已启动教练。")
    voice.off=a.quiet
    if a.quiet:
        uvicorn.run(app,host=HOST,port=a.port,log_level="warning",access_log=False,ws="none")
        return
    write_json(CFG_PATH,cfg)
    restore_speech()
    atexit.register(close_speech)
    atexit.register(conversation_link.release_retained)
    threading.Thread(target=start_engine,daemon=True,name="engine").start()
    threading.Thread(target=hotkey_loop,daemon=True,name="hotkeys").start()
    if not voice.off:
        def later() -> None:
            for _ in range(40):
                if port_open(a.port, 0.2):
                    break
                time.sleep(0.15)
            else:return
            webbrowser.open(f"http://{HOST}:{a.port}/")
        threading.Thread(target=later, daemon=True, name="window").start()
    if not voice.off:
        voice.board.start(stop,lambda: capture._target() if coach.playing else None)
        def chat_target():
            if (not cfg.get('room_subtitles',True) or lobby_blocked() or time.monotonic()-_last_client>45
                    or not (lounge.enabled or voice.desk_job or linked.owner)):
                return None
            return route.subs.desktop_target(cfg.get("room_display")=="active")
        voice.room_board.start(stop,chat_target)
    threading.Thread(target=voice.loop, daemon=True, name="voice").start()
    threading.Thread(target=gpt.loop, daemon=True, name="gpt").start()
    threading.Thread(target=claude.loop, daemon=True, name="claude").start()
    threading.Thread(target=gpt_deep.loop, daemon=True, name="gpt-deep").start()
    threading.Thread(target=claude_deep.loop, daemon=True, name="claude-deep").start()
    threading.Thread(target=game_room.loop, daemon=True, name="match-room").start()
    threading.Thread(target=coach.live_loop, daemon=True, name="live").start()
    uvicorn.run(app,host=HOST,port=a.port,log_level="warning",access_log=False,ws="none")


if __name__ == "__main__":
    main()
