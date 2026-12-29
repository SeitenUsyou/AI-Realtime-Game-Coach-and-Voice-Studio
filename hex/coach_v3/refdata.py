"""Inputs are visible champion and card names, never past performance or player identity."""
SPELLS = {"1": "净化", "3": "虚弱", "4": "闪现", "6": "幽灵疾步", "7": "治疗术", "13": "清晰术", "14": "引燃", "21": "屏障", "32": "标记（雪球）"}

class Ref:
    def __init__(self, folder, log):
        self.stats={}
        self.more={"champs":{},"augs":{}}

    def champ(self, key):return {}
    def grade(self, key, name):return {}
    def aug(self,name):return {}
    def wish(self,key,n=6):return {}
    def best_cards(self,key,names):return []
    def tiers_text(self,key):return ""
    def aug_hint(self,key,n=9):return ""
    def mods(self,cid,mode):return {}
    def mod_text(self,cid,mode):return ""
    def shape(self,ids,data):return {}
    def compare(self,mine,foes,data):return []

    def cards_text(self,key,names,places):
        seen=[str(n)[:32] for n in names if n]
        if not seen:return ""
        return "屏幕识别候选，按位置核对，无法确认时先问玩家。"+"、".join(seen[:4])

    def plan(self,key,level,read,foes,short_lives,want,took,n=4):
        lean=[]
        if len(read.get("tank") or [])>=2:lean.append("持续伤害")
        if read.get("heal"):lean.append("压制回血")
        if short_lives>=2:lean.insert(0,"保命")
        return {"rows":{},"skip":[],"lean":lean[:2],"next":next((x for x in (7,11,15) if x>level),0)}

    def pack(self,cid,data,mode="KIWI"):
        c=data.champs.get(cid) or {}
        return dict(stat=None,builds=[],items=[],spells=[],fate=[],wish={},mods="",score=None,
                    ally=c.get("ally") or [],foe=c.get("foe") or [])

    def about(self):
        return dict(patch="",as_of="",games=0,official="16.24.1",mods_patch="",sources=[])
