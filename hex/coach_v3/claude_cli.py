"""用官方 Claude Code 程序回答教练的提问，走这台电脑上自己登录的 Claude 会员，不用 API 密钥。

程序原样调用，不给任何工具（不能读写文件、不能跑命令、不能上网），只收文字和截图、只回文字。
对局里开着一个常驻会话，省掉每次启动的时间；问过几次就换新会话，免得越聊越长、越费额度。
"""
from __future__ import annotations

import glob
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

MODELS = {"claude-sonnet-5-6": "Sonnet 5.6", "claude-haiku-5-5": "Haiku 5.5", "claude-opus-5-6": "Opus 5.6"}
SYSTEM = "你是英雄联盟副屏教练。只用文字回答，严格按用户消息里要求的格式输出。先写 id 和 voice，尽快给出这一句。"
MAX_TURNS = 8      # 问满几次就换新会话
IDLE_CLOSE = 240   # 多少秒没事做就关掉会话
LIMIT_SOFT = 0.85  # 会员额度用到这里，不再自动更新，只回答按键、阵亡和开局
VOICE = re.compile(r'"voice"\s*:\s*("(?:[^"\\]|\\.)*")')
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _ver(p: str) -> List[int]:
    m = re.search(r"claude-code[\\/](\d+(?:\.\d+)+)", p)
    return [int(x) for x in m.group(1).split(".")] if m else [0]


def find_exe() -> str:
    """先找单独安装的 Claude Code，再找 Claude 桌面应用自带的（路径里有版本号，每次都重新找）。"""
    home, local, roam = Path.home(), os.environ.get("LOCALAPPDATA", ""), os.environ.get("APPDATA", "")
    own = home / ".local" / "bin" / ("claude.exe" if sys.platform == "win32" else "claude")
    if own.is_file():
        return str(own)
    w = shutil.which("claude")
    if w and not w.lower().endswith((".cmd", ".bat", ".ps1")):
        return w
    hits: List[str] = []
    for root, pat in ((local, r"Claude-Data\*\claude-code\*\*\claude.exe"), (local, r"Claude-Data\*\claude-code\*\claude.exe"), (roam, r"Claude\claude-code\*\claude.exe"), (roam, r"Claude\claude-code\*\*\claude.exe")):
        if root and sys.platform == "win32":
            hits += glob.glob(os.path.join(root, pat))
    return max(hits, key=lambda p: (_ver(p), os.path.getmtime(p))) if hits else ""


def child_env() -> Dict[str, str]:
    """只走会员登录：把 API 密钥一类的变量拿掉，免得悄悄变成按量付费。"""
    drop = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "ANTHROPIC_PROFILE", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
    env = {k: v for k, v in os.environ.items() if k.upper() not in drop}
    env["DISABLE_AUTOUPDATER"] = "1"
    return env


class Session:
    """一个常驻的 claude 进程。逐行读它的输出，放进队列。"""

    def __init__(self, exe: str, model: str, cwd: Path, system: str = SYSTEM, effort: str = "low"):
        cwd.mkdir(parents=True, exist_ok=True)
        self.model, self.effort, self.turns, self.rules, self.dead = model, effort, 0, "", False
        self.q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self.err: List[str] = []
        args = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--include-partial-messages", "--verbose",
                "--tools", "", "--safe-mode", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence", "--permission-mode", "dontAsk",
                "--system-prompt", system, "--model", model, "--effort", effort]
        self.p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(cwd), env=child_env(), creationflags=NO_WINDOW)
        threading.Thread(target=self._out, daemon=True, name="claude-out").start()
        threading.Thread(target=self._err, daemon=True, name="claude-err").start()

    def _out(self) -> None:
        for raw in self.p.stdout:  # type: ignore[union-attr]
            try:
                m = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                continue
            if isinstance(m, dict):
                self.q.put(m)
        self.dead = True
        self.q.put({"type": "_closed"})

    def _err(self) -> None:
        for raw in self.p.stderr:  # type: ignore[union-attr]
            self.err = (self.err + [raw.decode("utf-8", "replace").strip()])[-5:]

    def send(self, obj: Dict[str, Any]) -> None:
        self.p.stdin.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))  # type: ignore[union-attr]
        self.p.stdin.flush()  # type: ignore[union-attr]

    def close(self) -> None:
        self.dead = True
        try:
            self.p.stdin.close()  # type: ignore[union-attr]
        except OSError:
            pass
        try:
            self.p.wait(0.6)
        except subprocess.TimeoutExpired:
            self.p.kill()  # 只结束自己开的这一个


class Claude:
    def __init__(self, cfg: Dict[str, Any], log: Any, cwd: Path, stop: threading.Event, system: str = SYSTEM, limit: int = 0, tag: str = "Claude"):
        self.cfg, self.log, self.cwd, self.stop = cfg, log, cwd, stop
        self.system, self.limit, self.tag = system, limit, tag  # limit 不为 0 时是深度分析那一路
        self.tokens = 0
        self.bridge: Any = None
        self.wanted: Callable[[], bool] = lambda: False  # 现在在不在对局里
        self.banner: Callable[[str, str], None] = lambda t, lv: None
        self.s: Optional[Session] = None
        self.exe = ""
        self.login: Optional[bool] = None
        self.error = ""
        self.checked = -999.0
        self.used = 0.0
        self.fails = 0
        self.cool = 0.0
        self.quota: Dict[str, Any] = {}
        self.game: Dict[str, Any] = self._zero()
        self.last_game: Dict[str, Any] = {}

    # ---- 状态
    @staticmethod
    def _zero() -> Dict[str, Any]:
        return {"n": 0, "in": 0, "out": 0, "from": None, "to": None}

    def on(self) -> bool:
        return not self.cfg.get("match_link") and self.cfg.get("answer_by") == "claude"

    def limited(self) -> bool:
        return self.quota.get("status") == "rejected" and time.time() < float(self.quota.get("resets") or 0)

    def save_mode(self) -> bool:
        return float(self.quota.get("five_hour") or 0) >= LIMIT_SOFT and time.time() < float(self.quota.get("five_resets") or 0)

    def ready(self) -> bool:
        return bool(self.exe) and self.login is True and not self.limited() and time.monotonic() >= self.cool

    def text(self) -> str:
        if self.login is None and not self.error:
            return "正在检查 Claude Code"
        if not self.exe:
            return "这台电脑上没有找到 Claude Code，请在设置的账号登录页查看 Claude Code 入口"
        if not self.login:
            return "Claude Code 还没登录，请在设置的账号登录页查看 Claude Code 入口"
        if self.limited():
            return f"Claude 会员额度用完了，{self._at(self.quota.get('resets'))} 恢复。可以先在设置里换回 Gemini"
        if time.monotonic() < self.cool:
            return f"Claude 刚才连续出错，稍后再试：{self.error[:80]}"
        t = f"已登录，用的是 {MODELS.get(self.cfg.get('claude_model', ''), '')}"
        if self.quota.get("five_hour") is not None:
            t += f"，会员额度 5 小时已用 {self.quota['five_hour']:.0%}"
            if self.quota.get("seven_day") is not None:
                t += f"、本周已用 {self.quota['seven_day']:.0%}"
        return t + ("。快用完了，自动更新先停下" if self.save_mode() else "")

    @staticmethod
    def _at(ts: Any) -> str:
        if not ts:
            return "稍后"
        far = float(ts) - time.time() > 20 * 3600
        return time.strftime("%m-%d %H:%M" if far else "%H:%M", time.localtime(float(ts)))

    def snapshot(self) -> Dict[str, Any]:
        return {"on": self.on(), "ready": self.ready(), "found": bool(self.exe), "login": self.login, "text": self.text(), "model": self.cfg.get("claude_model"), "models": MODELS,
                "quota": self.quota, "game": self.game if self.game["n"] else self.last_game, "save": self.save_mode()}

    def check(self) -> None:
        """有没有装、有没有用会员登录。不读凭据，不记邮箱。"""
        self.checked = time.monotonic()
        was = (self.exe, self.login)
        self.exe = str(self.cfg.get("claude_exe") or "") or find_exe()
        if not self.exe:
            self.login = False
        else:
            try:
                r = subprocess.run([self.exe, "auth", "status", "--json"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20, env=child_env(), creationflags=NO_WINDOW)
                o = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
                self.login = bool(o.get("loggedIn")) and "key" not in str(o.get("authMethod") or "").lower()
            except (OSError, ValueError, subprocess.SubprocessError) as e:
                self.login, self.error = False, f"检查登录失败：{type(e).__name__}"
        if (self.exe, self.login) != was:
            self.log.log(self.tag, self.text(), "INFO" if self.login else "WARN")

    # ---- 会话
    def _open(self) -> Session:
        s = Session(self.exe, self.cfg.get("claude_model") or "claude-sonnet-5-6", self.cwd, self.system, self.effort())
        self.used = time.monotonic()
        return s

    def effort(self) -> str:
        return str(self.cfg.get("claude_effort") or "medium") if self.limit else "low"

    def _shut(self) -> None:
        if self.s:
            self.s.close()
            self.s = None

    def loop(self) -> None:
        while not self.stop.wait(0.05):
            try:
                self._step()
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"[:160]
                active=self.bridge.cur
                if active and active.get("by")=="claude":
                    self.bridge.report(active["id"],"error","Claude Code 连接已断开")
                self.log.error(self.tag, "回答", e)
                self._shut()
                self.stop.wait(1.0)
        self._shut()

    def _step(self) -> None:
        if not self.on() or not self.cfg.get("bridge_enabled",True):
            self._shut()
            self.stop.wait(0.3)
            return
        now = time.monotonic()
        if now - self.checked > (600 if self.login else 10):
            self.check()
        if self.s and (self.s.dead or self.s.model != self.cfg.get("claude_model") or self.s.effort != self.effort()):
            self._shut()
        if self.ready() and not self.s and self.wanted():
            self.s = self._open()  # 进对局就先开好，提问时不用等启动
        job = self.bridge.take(self.ready())
        if job:
            self._answer(job)
            if self.s and self.s.turns >= (1 if self.limit else MAX_TURNS):  # 深度分析每次资料都是全的，不用带着上一次
                self._shut()
        elif self.s and not self.wanted() and now - self.used > IDLE_CLOSE:
            self._shut()

    def _answer(self, job: Dict[str, Any]) -> None:
        jid, b = job["id"], self.bridge
        if not self.s:
            self.s = self._open()
        s, rules = self.s, job.get("rules") or ""
        text = (rules + "\n\n" if rules and rules != s.rules else "") + job["prompt"]
        content: List[Dict[str, Any]] = [{"type": "text", "text": text}]
        if job["img_b64"]:
            content.insert(0, {"type": "image", "source": {"type": "base64", "media_type": job["mime"], "data": job["img_b64"]}})
        s.send({"type": "user", "message": {"role": "user", "content": content}})
        s.rules, self.used = rules, time.monotonic()
        s.turns += 1
        b.report(jid, "sent", "")
        out, spoke, asked_stop, t0 = "", False, 0.0, time.monotonic()
        while not self.stop.is_set():
            if not b.alive(jid) and not asked_stop:  # 有更急的提问，这条不要了
                asked_stop = time.monotonic()
                s.send({"type": "control_request", "request_id": "stop-" + jid, "request": {"subtype": "interrupt"}})
            if asked_stop and time.monotonic() - asked_stop > 2.5:
                self._shut()
                b.report(jid, "idle", "")
                return
            if time.monotonic() - t0 > (self.limit or 60):
                self._bad(jid, f"{self.limit or 60} 秒没有答完")
                return
            try:
                m = s.q.get(timeout=0.1)
            except queue.Empty:
                continue
            k = m.get("type")
            if k == "_closed":
                self._bad(jid, "Claude Code 自己退出了：" + (" ".join(s.err)[-160:] or "没有说明"))
                return
            if k == "stream_event":
                e = m.get("event") or {}
                if e.get("type") == "message_start":
                    b.stage(jid, "gen_start")
                d = e.get("delta") or {}
                if d.get("type") == "text_delta":
                    if not out:
                        b.stage(jid, "first_text")
                    out += d.get("text") or ""
                    if self.limit:
                        if "}" in (d.get("text") or "") and b.alive(jid):
                            b.feed(jid, out)
                    elif not spoke:
                        v = VOICE.search(out)
                        if v and re.search(r'"id"\s*:\s*"'+re.escape(jid)+'"',out[:v.start()]):
                            spoke = True
                            try:
                                line = str(json.loads(v.group(1), strict=False)).strip()
                            except ValueError:
                                line = ""
                            if line and b.alive(jid):
                                b.voice(jid, line)
            elif k == "rate_limit_event":
                self._limit(m.get("rate_limit_info") or {})
            elif k == "result":
                self._count(m.get("usage") or {}, jid)
                if asked_stop or not b.alive(jid):
                    b.report(jid, "idle", "")
                elif m.get("is_error") or not out.strip():
                    why = str(m.get("result") or m.get("subtype") or "没有内容")[:160]
                    if re.search(r"log ?in|authenticat|OAuth|401", why, re.I):
                        self.login, self.checked = False, time.monotonic()
                    self._bad(jid, why)
                else:
                    self.fails, self.error = 0, ""
                    b.reply(jid, out, False)
                    b.report(jid, "done", "")
                self.used = time.monotonic()
                return

    def _bad(self, jid: str, why: str) -> None:
        self.error = why
        self.fails += 1
        if self.fails >= 3:  # 连着出错就歇一会儿，不要一直耗额度
            self.fails, self.cool = 0, time.monotonic() + 60
        self.bridge.report(jid, "error", why)
        self._shut()

    # ---- 额度
    def _limit(self, r: Dict[str, Any]) -> None:
        w, was = r.get("unifiedWindows") or {}, self.quota.get("status")
        q = {"status": r.get("status"), "resets": r.get("resetsAt"), "kind": r.get("rateLimitType"), "five_resets": (w.get("five_hour") or {}).get("resetsAt"), "five_hour": None, "seven_day": None}
        for k in ("five_hour", "seven_day"):
            v = (w.get(k) or {}).get("utilization")
            q[k] = float(v) if isinstance(v, (int, float)) else self.quota.get(k)
        self.quota = q
        if q["five_hour"] is not None:
            self.game["from"] = q["five_hour"] if self.game["from"] is None else self.game["from"]
            self.game["to"] = q["five_hour"]
        if q["status"] == "rejected" and was != "rejected":
            self.log.log(self.tag, self.text(), "WARN")
            self.banner(self.text(), "warn")

    def _count(self, u: Dict[str, Any], jid: str) -> None:
        i = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens"))
        o = int(u.get("output_tokens") or 0)
        self.tokens = i + o
        entry=self.log.jobs.get(jid,{})
        g = self.last_game if entry.get("trigger")=="recap" else self.game
        if not g:g.update(self._zero())
        g["n"], g["in"], g["out"] = g["n"] + 1, g["in"] + i, g["out"] + o
        self.log.log(self.tag, f"{MODELS.get(self.s.model if self.s else '', '')} 读了 {i} 个新 token、旧的 {int(u.get('cache_read_input_tokens') or 0)} 个，写了 {o} 个", job=jid, quota=self.quota.get("five_hour"))

    def end_game(self) -> str:
        """一局打完，算这局用了多少。额度百分比是整个账号的，同时在用的别的 Claude 也算在里面。"""
        g, self.game = self.game, self._zero()
        self.last_game=g
        if not g["n"]:
            return ""
        t = f"这局问了 Claude {g['n']} 次"
        if g["from"] is not None and g["to"] is not None:
            t += f"，5 小时额度从 {g['from']:.0%} 到 {g['to']:.0%}（同时在用的别的 Claude 也算在内）"
        self.log.log(self.tag, t, tokens_in=g["in"], tokens_out=g["out"])
        return t
