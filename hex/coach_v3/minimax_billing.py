"""Manual, China-only MiniMax wallet and seven calendar days. Admin uses a dedicated optional Windows credential."""
from __future__ import annotations
import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext
import requests
import coach_keys

_CST = timezone(timedelta(hours=8))
_URL = {"balance":"https://api.minimax.cn/v1/admin/balance",
        "week":"https://api.minimax.cn/v1/admin/billing/costs"}
_ONE = threading.Lock()
_DAY = 86400
_LIMIT = 96 * 1024
_FIELDS = ("available_amount", "cash_balance", "voucher_balance", "overdraft_limit", "owed_amount")
_COST = ("discounted_amount", "voucher_amount", "actual_amount")


class _Notice(Exception):
    """Only fixed local explanations are safe to display."""


def _money(s):
    # The service uses exact decimal strings. Never round the seven days to cents.
    if type(s) is not str or not re.fullmatch(r"-?[0-9]{1,20}(?:\.[0-9]{1,24})?", s):
        raise ValueError()
    return Decimal(s)


def _date(sec, ts="%Y-%m-%d"):
    if type(sec) is not int or not 0 < sec <= 4102444800:
        raise ValueError()
    return datetime.fromtimestamp(sec, _CST).strftime(ts)


def _window():
    today = int(datetime.now(_CST).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    return today-7*_DAY, today


def _get(action, key, params):
    # No redirects, browser cookies, environment proxies, retries or provider error bodies.
    with requests.Session() as session:
        session.trust_env = False
        with session.get(_URL[action], headers={"Authorization":"Bearer "+key,
                         "Accept":"application/json","Cache-Control":"no-store"},
                         params=params, allow_redirects=False, stream=True, timeout=(4, 7)) as response:
            if response.status_code != 200:
                reason = {
                    400:"参数未被接受，请核对普通 API Key 的数字 ID 和所属空间。",
                    401:"管理密钥未通过验证。请在 MiniMax 中国站核对启用状态。",
                    403:"权限不足。请核对 Admin Key 类型和空间，普通语音密钥不能查账。",
                    429:"平台限制查询频率。请稍后再手动查询，每个空间每分钟最多查 5 次费用。",
                }.get(response.status_code, "平台暂未提供结果，请稍后到控制台核对。")
                raise _Notice(reason)
            deadline = time.monotonic() + 10
            body = bytearray()
            for block in response.iter_content(8192):
                if time.monotonic() > deadline or len(body)+len(block) > _LIMIT:
                    raise ValueError()
                body.extend(block)
            return json.loads(body.decode("utf-8"))


def _parse(kind, doc, window, filtered):
    if type(doc) is not dict or "error" in doc:
        raise ValueError()
    if kind == "balance":
        if doc["currency"] != "CNY":
            raise ValueError()
        return dict(kind=kind, as_of=_date(doc["balance_as_of"], "%Y-%m-%d %H:%M:%S"),
                    amounts={k:format(_money(doc[k]),"f") for k in _FIELDS})
    start, end = window
    if doc["has_more"] is not False or type(doc["data"]) is not list or len(doc["data"])>7:
        raise ValueError()
    by_day = {}
    for bucket in doc["data"]:
        st, stop, rows = bucket["start_time"], bucket["end_time"], bucket["results"]
        if (type(st) is not int or type(stop) is not int or st not in range(start,end,_DAY)
                or stop!=st+_DAY or st in by_day or type(rows) is not list or len(rows)>1):
            raise ValueError()
        if rows:
            amount = rows[0]["amount"]
            if amount["currency"] != "CNY":
                raise ValueError()
            by_day[st] = {name:_money(amount[name]) for name in _COST}
        else:
            by_day[st] = {name:Decimal(0) for name in _COST}
    with localcontext() as ctx:
        ctx.prec = 52
        totals = {name:format(sum((v[name] for v in by_day.values()),Decimal(0)),"f")
                  for name in _COST} if by_day else None
    days = [dict(day=_date(st), amounts={k:format(v,"f") for k,v in by_day[st].items()}
                 if st in by_day else None) for st in range(start,end,_DAY)]
    return dict(kind=kind, totals=totals, rows=days, reported=len(by_day), filtered=filtered)


def query(data, blocked):
    fields={"kind","admin","filter","manual"}
    if type(data) is not dict or set(data) not in (fields,fields|{"stored"}) or data.get("manual") is not True:
        return {"ok":False,"message":"请手动选择查询项目。"}
    key = data.pop("admin")
    kind, selected = data["kind"], data["filter"]
    if (type(kind) is not str or kind not in _URL or type(selected) is not str
            or (selected and (kind!="week" or not re.fullmatch("[1-9][0-9]{0,25}", selected)))):
        return {"ok":False,"message":"筛选只接受普通 API Key 的数字 ID，请勿粘贴密钥。"}
    if (type(key) is not str or ("stored" in data and key!="") or
            ("stored" not in data and not coach_keys.KEY.fullmatch(key))):
        return {"ok":False,"message":"请手动填写本次查询专用的 Admin Key。"}
    if not _ONE.acquire(blocking=False):
        return {"ok":False,"message":"正在处理上一次查询。"}
    try:
        if blocked():
            raise _Notice("仅限局外手动查询。")
        if "stored" in data:
            key=coach_keys.resolve(data,"minimax-admin","admin")
            if blocked():raise _Notice("仅限局外手动查询。")
        window = _window()
        params = {}
        if kind == "week":
            params = dict(start_time=window[0], end_time=window[1], bucket_width="1d",limit=7)
            if selected:
                params["api_key_ids"] = selected
        raw = _get(kind, key, params)
        if blocked():
            raise _Notice("已进入准备阶段，结果不再显示。")
        return {"ok":True, **_parse(kind,raw,window,bool(selected))}
    except (_Notice,coach_keys.Unavailable) as notice:
        return {"ok":False,"message":str(notice)}
    except requests.RequestException:
        return {"ok":False,"message":"无法连接 MiniMax 或查询超时。未自动重试。"}
    except Exception:
        return {"ok":False,"message":"未取得可核对的完整响应，请到平台查看。"}
    finally:
        key = None
        _ONE.release()
