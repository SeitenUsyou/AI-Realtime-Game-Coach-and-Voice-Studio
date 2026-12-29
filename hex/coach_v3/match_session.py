"""局内时钟和身份只供本机使用。英雄名、变身、名单长短都不能触发结算。"""
from collections import Counter
import math



def game_number(gd):
    value = str(gd.get("gameId") or "").strip()
    return value if value.isascii() and value.isdigit() and value.strip("0") else ""


class MatchSession:
    def __init__(self):
        self.serial = 0
        self.game = ""
        self.clock = None
        self.backward = None
        self.retired = set()
        self.bodies = {}
        self.changed = 0

    def _begin(self, gid, clock):
        if self.game:
            self.retired.add(self.game)
        self.game, self.clock = gid, clock
        self.serial += 1
        self.backward = None
        self.bodies.clear()
        self.changed = 0

    def accept(self, gd, *, closed=False):
        """None 表示这帧不能用。编号迟到时与当前局绑定，暂时缺失不清空。"""
        try:
            t = float(gd["gameTime"])
        except (ValueError, TypeError, KeyError):
            self.backward = None
            return None
        if not math.isfinite(t) or t < 0:
            self.backward = None
            return None
        gid = game_number(gd)
        if gid and gid in self.retired:
            return None
        if self.clock is None or (gid and self.game and self.game != gid):
            self._begin(gid, t)
        elif t < self.clock:
            # 已知同编号的旧帧、时钟轻微回退都不能切局。无编号时等两帧新时钟向前推进。
            if (gid and gid == self.game) or (self.clock - t <= 30 and not (t < 10 and self.clock - t > 5)):
                self.backward = None
                return None
            prev = self.backward
            self.backward = t
            if prev is None or not 0 < t - prev <= 8:
                return None
            self._begin(gid, t)
        else:
            self.backward = None
            if closed:
                return None  # 结算画面重复送来的最后几帧
            self.clock = t
            self.game = self.game or gid
        return "local-" + str(self.serial)

    @staticmethod
    def _key(player):
        name=str(player.get("riotId") or player.get("summonerName") or "")
        team = player.get("team")
        return (team, name.casefold()) if name and team else None

    def stable_players(self, raw, data):
        """仅对本局、同阵营、身份明确且见过本体的佛耶戈保持本体关联。
        临时形态的装备不能当作本人刚购买的装备。账号信息不进入教练局面或日志。
        """
        players = raw["allPlayers"]
        keys = [self._key(p) for p in players]
        counts = Counter(keys)
        updated = None
        for i, (p, key) in enumerate(zip(players, keys)):
            if not key or counts[key] != 1:
                continue
            cid = data.champ_id(p.get("rawChampionName",""),p.get("championName",""))
            if cid == "Viego":
                self.bodies[key] = {k: p[k] for k in ("championName","rawChampionName","championId","items") if k in p}
            elif key in self.bodies and cid:
                if updated is None:
                    updated = list(players)
                body = self.bodies[key]
                updated[i] = {**p, **body, "items":body.get("items",[]), "_temporary_form":cid}
                self.changed += 1
        return {**raw,"allPlayers":updated} if updated is not None else raw
