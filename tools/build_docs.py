"""Rewrite the cue tables in both manuals from studio/cues.py. `--check` fails when they are out of date."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from studio import cues  # noqa: E402

WHEN = {
    "start": ("进入对局 90 秒内，没有设练习目标", "First 90 seconds, no habit set"),
    "start_habit": ("进入对局 90 秒内，已设练习目标", "First 90 seconds, habit set"),
    "low_hp": ("生命降到 30% 或更低。回到 42% 以上后才会再次计算", "Health falls to 30% or less. Rearmed above 42%"),
    "death": ("阵亡，不属于下面两种情况", "You die, and neither case below applies"),
    "death_rich": ("阵亡时身上有 3000 金或更多", "You die holding 3000 gold or more"),
    "death_short": ("复活后 25 秒内再次阵亡", "You die within 25 seconds of respawning"),
    "respawn": ("复活", "You respawn"),
    "numbers_up": ("对方阵亡人数比我方多 2 人或以上，自己活着", "They have at least 2 more players dead, and you are alive"),
    "numbers_up_bridge": ("同上，大乱斗地图", "Same, on the Howling Abyss"),
    "numbers_down": ("我方阵亡人数比对方多 2 人或以上，自己活着", "Your team has at least 2 more players dead, and you are alive"),
    "multikill": ("自己拿到双杀或以上", "You get a double kill or better"),
    "ultimate": ("到 6 / 11 / 16 级，有技能点，大招还没加", "Level 6 / 11 / 16 with an unspent point and the ultimate not ranked"),
    "skill_point": ("技能点超过 8 秒没加，不在交战", "A skill point unspent for 8 seconds, outside a fight"),
    "gold": ("活着时手里有 3000 金或更多", "Alive and carrying 3000 gold or more"),
    "gold_bridge": ("同上，大乱斗地图（阵亡后才能买）", "Same, on the Howling Abyss (the shop opens only while dead)"),
    "objective_ours": ("我方拿下小龙、远古巨龙、大龙或先锋", "Your team takes a dragon, Elder Dragon, Baron or Herald"),
    "objective_theirs": ("对方拿下以上目标", "They take one of these"),
    "inhibitor_ours": ("对方水晶被摧毁", "Their inhibitor falls"),
    "inhibitor_theirs": ("我方水晶被摧毁", "Your inhibitor falls"),
    "farm": ("召唤师峡谷第 10 和第 20 分钟，打野和辅助除外", "Summoner's Rift at minute 10 and 20, except jungle and support"),
    "idle": ("没有其他提示。只显示，不朗读", "Nothing else to say. Shown, never spoken"),
    "end": ("对局结束", "The match ends"),
}
EXAMPLE = dict(hp=24, gold=3180, alive=12, n=2, level=6, minute=10, cs=68, rate="6.8")


def table(lang):
    head = ("| Situation | What you hear | Priority | Repeats after |" if lang == "en" else
            "| 什么时候 | 会听到什么 | 优先级 | 多久后可以再说 |")
    rows = [head, "| --- | --- | --- | --- |"]
    for key, (priority, cooldown, *_) in cues.CUES.items():
        facts = dict(EXAMPLE, what=cues.objective("DragonKill", lang), habit=cues.habit("spend", lang))
        line, why, _ = cues.say(key, lang, **facts)
        rank = {3: ("高", "High"), 2: ("中", "Medium"), 1: ("低", "Low"), 0: ("不播报", "Silent")}[priority][lang == "en"]
        wait = (f"{cooldown} s" if lang == "en" else f"{cooldown} 秒") if cooldown else ("each time" if lang == "en" else "每次发生")
        rows.append(f"| {WHEN[key][lang == 'en']} | **{line}**<br>{why} | {rank} | {wait} |")
    return "\n".join(rows)


def main():
    stale = False
    for lang, name in (("zh", "docs/manual.md"), ("en", "docs/manual.en.md")):
        path = ROOT / name
        before = path.read_text("utf8")
        after = re.sub(r"(<!-- cues -->\n).*?(<!-- /cues -->)", lambda m: m[1] + table(lang) + "\n" + m[2], before, flags=re.S)
        stale |= after != before
        if "--check" not in sys.argv:
            path.write_text(after, "utf8")
    if stale and "--check" in sys.argv:
        raise SystemExit("Run python tools/build_docs.py")


if __name__ == "__main__":
    main()
