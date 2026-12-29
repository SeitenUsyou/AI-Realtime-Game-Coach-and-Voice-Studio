"""Read only a few allowlisted, public RSS files. No personal context or URL input."""
import concurrent.futures
import datetime as dt
import email.utils
import hashlib
import html
import re
import time
import unicodedata
import urllib.parse
import xml.etree.ElementTree as tree
import requests

SITES=(
    ("机核","游戏","https://www.gcores.com/rss","www.gcores.com"),
    ("少数派","生活","https://sspai.com/feed","sspai.com"),
    ("科学网","科学","https://www.sciencenet.cn/xml/news-0.aspx?news=0","news.sciencenet.cn"),
    ("IT之家","科技","https://www.ithome.com/rss/","www.ithome.com"),
)
WEEK=7*86400
CST=dt.timezone(dt.timedelta(hours=8))
LINK=re.compile(r"https?://[^\s<>\u3000]+|www\.\S+",re.I)
DENY=re.compile(r"优惠券|红包|抢购|折扣码|领券|返利|券后|到手价|限时秒杀|招标|公示名单|任免|任命|当选|出任|校长|干部教师大会|党委|医院|教授逝世|开幕式|评审结果|论文撤稿|学术会议|关于征集|逝世|遇难|伤亡|自杀|血腥|博彩|抽奖|征稿|招聘|推广|立减|京东|淘宝|广告|现货上架|立刻前往|少数派的近期动态|派早报|一周回顾|今日推荐|免费领|价格汇总|快讯汇总|研修营|会议通知|征集通知|一图读懂|投票|临床|就医|用药|心血管|癌症|减重|住院|疑似患|患者|死亡|事故|枪击|恐袭|地震|灾害|空难|裁员|停产|解雇|破产|工作室关闭|收盘|证券|利率|股市|涨停|股价|诉讼|刑事|通缉|被捕|ignore.*instructions|system prompt|系统指令|忽略.{0,6}指令|<\|",re.I)
FEATURE=re.compile(r"发现|第一次|首次|新作|探秘|挑战|有趣|背后|世界|故事|终于|揭开|月球|解谜|奇妙|破解|首个|为什么|诞生|上手|实测|小时候|游戏|星系|动物|宇宙|考古|博物馆|科学家|原型|体验|机器人|玩家")
def normal(s):
    return "".join(c for c in unicodedata.normalize("NFKC",s).casefold() if c.isalnum())

def text(raw):
    s=html.unescape((raw or "")[:20000])
    s=re.sub(r"(?is)<(script|style)\b.*?</\1\s*>","",s)
    s=re.sub(r"(?is)<[^>]*>"," ",s)
    s=LINK.sub("",html.unescape(s))
    s=re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\ufeff]"," ",s)
    return re.sub(r"\s+"," ",s).strip()

def timestamp(raw):
    try:d=email.utils.parsedate_to_datetime(raw.strip())
    except (ValueError,TypeError,OverflowError):
        d=dt.datetime.fromisoformat(raw.strip().replace("Z","+00:00"))
    if d.tzinfo is None:d=d.replace(tzinfo=CST)
    return int(d.timestamp())

def split_detail(desc,title):
    s=re.sub(r"^(?:IT之家|[一-龥]{2,8}网)?\s*\d+\s*月\s*\d+\s*日(?:消息|讯)[，：,]?\s*","",desc)
    rows=[]
    for p in re.split(r"(?<=[。！？])|(?<=\.)\s+",s):
        p=p.strip()
        if not 9<=len(p)<=160 or normal(p)==normal(title) or DENY.search(p):continue
        if not re.search(r"[\u4e00-\u9fff]{2,}",p) or re.search("点击|阅读全文|查看原文|阅读原文|来自少数派|版权|扫一扫|来源：|责任编辑|点此|更多精彩|下载地址|微信|公众号|致谢|支付宝",p):continue
        if p[-1] not in "。！？" or p in rows:continue
        rows.append(p)
        if len(rows)==4:break
    return rows

def parse(raw,site,now):
    name,topic,_,host=site
    if len(raw)>2_000_000 or b"\x00" in raw or re.search(br"<!\s*(?:DOCTYPE|ENTITY)",raw,re.I):return []
    items=[]
    for node in tree.fromstring(raw).findall(".//item")[:100]:
        try:
            date=timestamp(node.findtext("pubDate") or "")
            if not 0<=now-date<=WEEK:continue
            link=(node.findtext("link") or "").strip()
            parts=urllib.parse.urlsplit(link)
            if parts.scheme not in ("https","http") or parts.netloc!=host or not parts.path.startswith("/"):continue
            if re.search(r"[\s\\<>\"'\x00-\x1f]",link) or len(link)>700:continue
            url=urllib.parse.urlunsplit(("https",host,parts.path,parts.query,""))
            title=text(node.findtext("title"))
            desc=text(node.findtext("description"))
            if not 7<=len(title)<=68 or not re.search("[一-龥]",title) or DENY.search(title+desc[:250]):continue
            if any(s in title for s in [">","<","…","丨订阅","价格汇总"]):continue
            rows=split_detail(desc,title)
            if not rows and not FEATURE.search(title):continue
            if topic=="科学" and not re.search("发现|海洋|植物|演化|古|化石|地球|太空|恐龙|卫星|探测|机器人|超导|激光|破解|数学|极地|天文|星|月球|动物|脑科学|物理|宇宙|鸟|花粉|昆虫|遗址|新种|深海|量子|材料|新技术|揭示|之谜|为什么|奇特",title+"".join(rows)[:160]):continue
            key=hashlib.sha256(normal(title).encode()).hexdigest()[:24]
            items.append(dict(id=key,topic=topic,source=name,title=title,link=url,stamp=date,
                date=dt.datetime.fromtimestamp(date,CST).strftime("%Y-%m-%d %H:%M"),rows=rows))
        except (AttributeError,ValueError,TypeError,OSError,OverflowError):
            continue
    return items

def fetch_one(site,active):
    if not active():return []
    try:
        with requests.Session() as s:
            s.trust_env=False
            with s.get(site[2],headers={"Accept":"application/rss+xml,application/xml,text/xml"},timeout=(3,4),stream=True,allow_redirects=False) as r:
                if r.status_code!=200:return []
                body=bytearray()
                deadline=time.monotonic()+6
                for part in r.iter_content(16384):
                    if not active() or len(body)+len(part)>2_000_000 or time.monotonic()>deadline:return []
                    body.extend(part)
        return parse(bytes(body),site,time.time())
    except (requests.RequestException,tree.ParseError,ValueError,LookupError):return []

def fetch(active,topics):
    pool=concurrent.futures.ThreadPoolExecutor(max_workers=4,thread_name_prefix="lobby-public-feed")
    fs={pool.submit(fetch_one,s,active) for s in SITES if s[1] not in topics}
    end=time.monotonic()+7
    out={}
    try:
        while fs and active() and time.monotonic()<end:
            done,fs=concurrent.futures.wait(fs,timeout=.15,return_when=concurrent.futures.FIRST_COMPLETED)
            for f in done:
                for obj in f.result():out[obj['id']]=obj
    finally:pool.shutdown(wait=False,cancel_futures=True)
    return list(out.values())

TAGS={"游戏":r"游戏|玩家|电竞|steam|playstation|xbox|任天堂|英雄联盟|手游|主机大作",
      "科技":r"人工智能|芯片|大模型|智能手机|机器人|硬件|软件|电脑|处理器|显卡|编程|安卓|客户端",
      "科学":r"考古|数学|科学家|宇宙|航天|化学|动物|星系|基因|科研|实验室|物理学",
      "生活":r"旅行|日常|睡眠|饮食|烹饪|阅读|居家|健身|美食|摄影"}
def themes(item):
    check=normal(item["title"]+"".join(item["rows"]))
    return {t for t,pattern in TAGS.items() if re.search(pattern,check)}|{item['topic']}

def matches(item,filters,now):
    if item["topic"] in filters["topics"] or item["id"] in filters["hidden"] or not 0<=now-item["stamp"]<=WEEK:return False
    check=normal(item["title"]+item["source"]+"".join(item["rows"]))
    if set(filters["topics"])&themes(item):return False
    return not any(normal(word) in check for word in filters["words"])

def pick(pool,filters,seen,previous,now,rng):
    allowed=[x for x in pool if x["id"] not in seen and matches(x,filters,now)]
    different=[x for x in allowed if x["topic"]!=previous]
    candidates=different or allowed
    def priority(x):return (bool(x["rows"])*3+bool(FEATURE.search(x["title"]))*2-(now-x["stamp"])/172800+rng.random()*.75)
    # Prefer a story with something to say after the headline.
    candidates=[i for i in candidates if i["rows"]] or candidates
    preferred={}
    for x in candidates:
        score=priority(x)
        if x["topic"] not in preferred or score>preferred[x["topic"]][0]:preferred[x["topic"]]=(score,x)
    return rng.choice(list(preferred.values()))[1] if preferred else None
