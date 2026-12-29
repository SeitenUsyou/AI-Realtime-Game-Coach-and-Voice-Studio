# -*- coding: utf-8 -*-
"""教练日志：每件事一行，能按一次提问把“截图、发出、AI 开写、拿到第一句、开口”串起来看。

logs/日期.jsonl 保留 14 天；reports/ 里每局一份能直接读的总结。写入前会抹掉密钥、邮箱和系统用户名。
"""
from __future__ import annotations

import io
import json
import re
import statistics
import sys
import threading
import time
import traceback
import zipfile
from collections import OrderedDict, deque
from pathlib import Path
from typing import Any, Dict, List, Optional

KEEP_DAYS, DAY_LIMIT = 14, 20 * 1024 * 1024
SCRUB = (
    (re.compile(r"AIza[\w-]{20,}|sk-[\w-]{16,}|eyJ[\w-]{20,}[\w.\-]*"), "[密钥]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[邮箱]"),
    (re.compile(r"([A-Za-z]:[\\/]+Users[\\/]+)[^\\/\"\s]+"), r"\1[用户]"),
    (re.compile(r"(remoting-auth-token=)[\w-]+"), r"\1[密钥]"),
)
STAGES = ("queued", "picked", "injected", "gen_start", "first_text", "voice", "reply", "speak")
STAGE_CN = {"queued": "排队", "picked": "取走", "injected": "填好并发送", "gen_start": "AI 开始写", "first_text": "出现第一个字",
            "voice": "拿到要说的话", "reply": "整条回复完成", "speak": "开口"}
TRIGGER_CN = {"opening": "开局讲解", "death": "阵亡分析", "augment": "选强化", "ask": "F6 提问", "patrol": "例行更新", "recap": "赛后复盘", "test": "测试",
              "deep": "深度分析", "deep_recap": "深度复盘"}
SIDE = ("test", "recap", "deep", "deep_recap")  # 不算进“多久开口”的统计


def scrub(s: Any) -> str:
    s = str(s)
    for pat, rep in SCRUB:
        s = pat.sub(rep, s)
    return s


class Logbook:
    def __init__(self, root: Path):
        self.dir, self.reports = root / "logs", root / "reports"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.reports.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.ring: deque = deque(maxlen=500)
        self.jobs: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
        self.last_err: Dict[str, Any] = {"key": "", "n": 0, "t": 0.0}
        self.speech: List[Dict[str, Any]] = []
        self.match: Dict[str, Any] = {}
        self._clean()

    def _clean(self) -> None:
        old = time.time() - KEEP_DAYS * 86400
        for p in self.dir.glob("*.jsonl"):
            try:
                if p.stat().st_mtime < old:
                    p.unlink()
            except OSError:
                pass

    def path(self) -> Path:
        return self.dir / time.strftime("%Y-%m-%d.jsonl")

    def log(self, cat: str, msg: str, level: str = "INFO", **kw: Any) -> None:
        now = time.time()
        row = {"t": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)) + ".%03d" % int(now % 1 * 1000), "lv": level, "cat": cat, "msg": scrub(msg)[:1200]}
        for k, v in kw.items():
            row[k] = scrub(v)[:4000] if isinstance(v, str) else v
        with self.lock:
            if level == "ERROR":  # 同一个错误每秒都来时，合并成一条计数
                key = cat + row["msg"][:120]
                if key == self.last_err["key"] and now - self.last_err["t"] < 60:
                    self.last_err["n"] += 1
                    return
                if self.last_err["n"]:
                    self._write({"t": row["t"], "lv": "WARN", "cat": "日志", "msg": f"上一个错误又重复了 {self.last_err['n']} 次"})
                self.last_err = {"key": key, "n": 0, "t": now}
            self._write(row)

    def _write(self, row: Dict[str, Any]) -> None:
        self.ring.append(row)
        try:
            p = self.path()
            if p.exists() and p.stat().st_size > DAY_LIMIT:
                return
            with open(p, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def error(self, cat: str, where: str, exc: BaseException) -> None:
        self.log(cat, f"{where}：{type(exc).__name__}: {exc}", "ERROR", trace="".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-3000:])

    def hook_crashes(self) -> None:
        def on_thread(a: Any) -> None:
            if a.exc_type is not SystemExit:
                self.error("崩溃", f"线程 {a.thread.name if a.thread else '?'}", a.exc_value or a.exc_type())
        threading.excepthook = on_thread

        def on_main(tp: Any, e: BaseException, tb: Any) -> None:
            self.error("崩溃", "主程序", e)
            sys.__excepthook__(tp, e, tb)
        sys.excepthook = on_main

    # ---- 一次提问的全过程
    def job(self, jid: str, stage: str, **kw: Any) -> None:
        with self.lock:
            j = self.jobs.get(jid) or self.match.get("jobs", {}).get(jid)
            if j is None:
                j = self.jobs[jid] = {"id": jid, "at": time.strftime("%H:%M:%S"), "t": {}, "state": "进行中"}
                while len(self.jobs) > 200:
                    self.jobs.popitem(last=False)
            new_queue = stage == "queued" and stage not in j["t"]
            if stage in STAGES and stage not in j["t"]:
                j["t"][stage] = time.monotonic()
            j.update(kw)
            # 只在首次排队时认领，上一局晚到的回复和开口不会跨局。
            # 留下本局的引用，不依赖全局 200 条滚动窗口的长度和位置。
            if new_queue and self.match and j.get("trigger") not in SIDE:
                self.match["jobs"][jid] = j

    def close_job(self, jid: str, state: str, note: str = "") -> None:
        with self.lock:
            j = self.jobs.get(jid) or self.match.get("jobs", {}).get(jid)
            if not j or j["state"] != "进行中":
                return
            j["state"], j["note"] = state, note
            row = self.job_row(j)
        self.log("提问", f"{row['trigger']} {state}：{row['line']}" + (f"；{note}" if note else ""), "INFO" if state == "完成" else "WARN", job=jid,
                 **{k: row[k] for k in ("steps", "variant", "chars", "img_kb","provider","sent","screen_note") if row.get(k) is not None})

    def job_row(self, j: Dict[str, Any]) -> Dict[str, Any]:
        t0, steps = j["t"].get("queued"), OrderedDict()
        for s in STAGES:
            if s in j["t"] and t0 is not None and j["t"][s] >= t0:
                steps[STAGE_CN[s]] = round(j["t"][s] - t0, 2)
        line = "，".join(f"{k} {v:.1f}s" for k, v in steps.items() if k != "排队") or "还没被取走"
        return {"id": j["id"], "at": j["at"], "trigger": TRIGGER_CN.get(j.get("trigger", ""), j.get("trigger", "")), "state": j["state"], "note": j.get("note", ""),
                "steps": steps, "line": line, "variant": j.get("variant"), "chars": j.get("chars"), "img_kb": j.get("img_kb"),"screen_note":j.get("screen_note",""),"provider":j.get("provider",""),"sent":"injected" in j["t"]}

    def timing(self, last: int = 40) -> Dict[str, Any]:
        """最近若干次的诊断数据，跨对局。"""
        with self.lock:
            js = [j for j in self.jobs.values() if "queued" in j["t"] and not str(j.get("trigger")).startswith("deep")]
            return self._timing(js[-last:] if last > 0 else [])

    def match_timing(self) -> Dict[str, Any]:
        """当前一局的统计，赛后报告也使用同一口径。"""
        with self.lock:
            return self._timing(list(self.match.get("jobs", {}).values()))

    @staticmethod
    def _timing(js: List[Dict[str, Any]]) -> Dict[str, Any]:
        # 只对完成的请求计算中位数。先拿到半句话、随后作废的请求仍计入总数。
        done = [j["t"] for j in js if j["state"] == "完成"]
        pending = sum(j["state"] == "进行中" for j in js)
        void = sum(j["state"] == "作废" for j in js)
        result = {"n": len(js), "ok": len(done), "pending": pending, "void": void,
                  "unused": len(js) - len(done) - pending - void, "samples": {}}
        for name, start, end in (
            ("wait", "queued", "picked"), ("inject", "picked", "injected"),
            ("think", "injected", "first_text"), ("voice", "queued", "voice"),
            ("full", "queued", "reply"), ("speak", "voice", "speak"), ("audible", "queued", "speak"),
        ):
            secs = [ts[end] - ts[start] for ts in done if start in ts and end in ts and ts[end] >= ts[start] >= ts["queued"]]
            result["samples"][name] = len(secs)
            result[name] = round(statistics.median(secs), 1) if secs else None
        return result

    # ---- 说了什么、没说什么
    def say(self, text: str, src: str, spoken: bool, reason: str = "", **kw: Any) -> None:
        row = {"at": time.strftime("%H:%M:%S"), "text": scrub(text)[:160], "src": src, "spoken": spoken, "reason": scrub(reason)}
        with self.lock:
            self.speech.append(row)
            del self.speech[:-120]
            if self.match and (not kw.get("job") or kw["job"] in self.match["jobs"]):
                self.match["said" if spoken else "quiet"].append(row)
        self.log("说话", ("说：" if spoken else "没说：") + (text or "（空）"), src=src, **({"reason": reason} if reason else {}), **kw)

    def deep(self, clock: str, why: str, secs: float, line: str) -> None:
        with self.lock:
            if self.match:
                self.match["deep"].append({"clock": clock, "why": why, "secs": round(secs), "line": scrub(line)[:120]})

    # ---- 每局报告
    def start_match(self, champ: str, mode: str) -> None:
        with self.lock:
            self.match = {"champ": champ, "mode": mode, "at": time.strftime("%Y-%m-%d_%H%M"), "said": [], "quiet": [], "jobs": {}, "deep": []}
        self.log("对局", f"开始：{champ}（{mode}）")

    def end_match(self, rep: Dict[str, Any]) -> Optional[Path]:
        with self.lock:
            m, self.match = self.match, {}
            if not m or not rep:
                return None
            # 冻结在结算时刻，后续到达的回调留在诊断日志里。
            js = [dict(j, t=dict(j["t"])) for j in m["jobs"].values()]
            tm = self._timing(js)
            groups: Dict[str, List[Dict[str, Any]]] = {}
            for j in js:
                trigger = j.get("trigger") or "其他"
                groups.setdefault(TRIGGER_CN.get(trigger, trigger), []).append(j)
            by_trigger = {k: self._timing(group) for k, group in groups.items()}
        reasons: Dict[str, int] = {}
        for q in m["quiet"]:
            k = re.sub(r"\d+(\.\d+)?%?", "N", q["reason"])
            reasons[k] = reasons.get(k, 0) + 1
        def delay(stats: Dict[str, Any], name: str) -> str:
            v = stats[name]
            return "—" if v is None else f"{v:.1f} 秒（{stats['samples'][name]} 次）"

        L = [f"# {rep['champ']} · {rep['mode_cn']} · {rep['result'] or '胜负未知'}", "",
             f"{m['at']}，时长 {rep['clock']}，比分 {rep['score']}，{rep['kda']}，参团 {rep['kp']}%", "",
             f"- 最多攒到 {rep['max_gold']} 金，结束时剩 {rep['gold_left']} 金，带着 3000 金以上阵亡 {rep['rich_deaths']} 次",
             f"- 本局提问 {tm['n']} 次，完成 {tm['ok']} 次，作废 {tm['void']} 次，失败或未采用 {tm['unused']} 次，结算时仍在处理 {tm['pending']} 次",
             f"- 说了 {len(m['said'])} 句，忍住没说 {len(m['quiet'])} 句"]
        if js:
            L += ["", "## 本局响应时间", "",
                  "从排队开始计时，按已完成且记录到该阶段的请求计算中位数。括号内是样本数，缺少数据时显示“—”。测试和赛后复盘单独记录。", "",
                  "| 提问类型 | 完成 / 提问 | 拿到首句 | 开始播报 | 完整回复 |",
                  "| --- | ---: | ---: | ---: | ---: |"]
            for label, stats in [("本局合计", tm), *by_trigger.items()]:
                L.append(f"| {label} | {stats['ok']} / {stats['n']} | {delay(stats, 'voice')} | {delay(stats, 'audible')} | {delay(stats, 'full')} |")
        if js:
            L += ["", "## 逐次核对", "",
                  "手动提问从按键计时，自动提问从排队计时，单位为秒。强化位置按本机识别顺序从左数。播放回调不代表耳机实际出声。空缺和静音自检不算实测起声。", "",
                  "| 对局时间 | 触发 | 本机读牌 | 完整推荐 | 强化首选 | 收到首句 | 播放回调 | 状态 |",
                  "| --- | --- | ---: | ---: | --- | ---: | ---: | --- |"]
            for job in js:
                ticks = job["t"]
                manual = job.get("trigger") in ("ask","augment")
                zero = job.get("pressed") if manual else ticks.get("queued")
                def delta(value):
                    if zero is None or value is None or value < zero:
                        return "—"
                    return f"{value-zero:.3f}"
                pick = job.get("pick")
                position = f"第 {pick[0]} 张 / 共 {pick[1]} 张" if pick else "—"
                label = TRIGGER_CN.get(job.get("trigger"), "其他")
                speech = "静音自检" if job.get("silent_test") else delta(ticks.get("speak"))
                decision = job.get("pick_at") if job.get("trigger")=="augment" else ticks.get("reply")
                L.append(f"| {job.get('game_clock') or '—'} | {label} | {delta(job.get('ocr_at'))} | {delta(decision)} | {position} | {delta(ticks.get('voice'))} | {speech} | {job['state']} |")
        if m["deep"]:
            L += ["", "## 深度分析", ""] + [f"- {x['clock']}（{x['why']}，{x['secs']} 秒写完）{x['line']}" for x in m["deep"]]
        L += ["", "## 阵亡", ""]
        L += [f"- {d['clock']} Lv{d['level']}，被{'、'.join(d['by'][:4]) or '未知'}击杀，身上 {d['gold']} 金，这条命活了 {d['alive']:.0f} 秒" for d in rep["deaths"]] or ["- 没有阵亡"]
        L += ["", "## 说过的话", ""] + [f"- {x['at']}（{x['src']}）{x['text']}" for x in m["said"]]
        if reasons:
            L += ["", "## 没说的原因", ""] + [f"- {v} 次：{k}" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])]
        name = f"{m['at']}_{re.sub(r'[^0-9A-Za-z一-鿿]', '', rep['champ'])}"
        number = 1
        while True:
            p = self.reports / (f"{name}.md" if number == 1 else f"{name}_{number:02d}.md")
            try:
                with p.open("x", encoding="utf-8") as f:
                    f.write("\n".join(L) + "\n")
                break
            except FileExistsError:
                number += 1
            except OSError as e:
                self.error("日志", "写每局报告", e)
                return None
        self.log("对局", f"结束：{rep['champ']} {rep['kda']} {rep['result']}", report=str(p.name))
        return p

    def view(self, cat: str = "", level: str = "", limit: int = 200) -> List[Dict[str, Any]]:
        with self.lock:
            rows = list(self.ring)
        return [r for r in reversed(rows) if (not cat or r["cat"] == cat) and (not level or r["lv"] == level or (level == "WARN" and r["lv"] == "ERROR"))][:limit]

    def bundle(self, extra: Dict[str, Any]) -> bytes:
        """诊断包：最近两天日志、最近几局报告和当前状态。不含截图、密钥和其他玩家名字。"""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(self.dir.glob("*.jsonl"))[-2:]:
                z.writestr("logs/" + p.name, p.read_text(encoding="utf-8", errors="replace"))
            for p in sorted(self.reports.glob("*.md"))[-5:]:
                z.writestr("reports/" + p.name, p.read_text(encoding="utf-8", errors="replace"))
            z.writestr("status.json", scrub(json.dumps(extra, ensure_ascii=False, indent=2, default=str)))
        return buf.getvalue()
