"""What the coach says. Every cue states a fact the player can already see, then offers two options.

Riot's game policy asks tools to highlight decisions and give choices, never to dictate them.
tests/test_live_match.py checks that each explanation below keeps that shape.
"""
# key: (priority, cooldown in seconds, tone, Chinese (line, why), English (line, why))
# Priority 3 may interrupt a fight. Priority 2 waits for a gap. Priority 1 is quiet housekeeping.
CUES = {
    "start": (2, 0, "proud",
              ("教练就位。先看看对面阵容，谁最难处理？", "可以先想好自己要躲谁，也可以先想好跟着哪位队友进场。"),
              ("Coach ready. Look at their team: who is hardest to deal with?", "Pick one enemy to stay away from, or pick one ally to follow into fights.")),
    "start_habit": (2, 0, "proud",
                    ("这局只练一件事。{habit}", "做到一次就算赚到，打完我来对比。也可以随时换一个目标。"),
                    ("One habit this game. {habit}", "Doing it once already counts, and I will compare afterwards. Or switch to another goal any time.")),
    "low_hp": (3, 45, "urgent",
               ("剩余生命 {hp}%，先想好退路。", "可以退到队友或防御塔旁边，也可以等关键技能好了再回头。"),
               ("{hp}% health left. Know your way out.", "Fall back towards an ally or a tower, or wait until your key ability is ready again.")),
    "death": (2, 0, "gentle",
              ("先缓一口气。刚才是从哪里开始危险的？", "可能是站位太靠前，也可能是进场时队友还没跟上。选一个，复活后试着改。"),
              ("Take a breath. Where did that start to go wrong?", "Maybe you stood too far forward, or maybe you went in before your team. Pick one to change.")),
    "death_rich": (2, 0, "gentle",
                   ("阵亡时身上有 {gold} 金。看看哪件装备已经买得起。", "可以直接补完一件大件，也可以先买能让自己多活一会儿的小件。"),
                   ("You died holding {gold} gold. See what you can afford now.", "Finish a full item, or buy the small piece that keeps you alive a little longer.")),
    "death_short": (2, 0, "gentle",
                    ("复活后 {alive} 秒又倒下了。下次等等队友？", "可以先和队友会合再走，也可以换一条离对面更远的路线。"),
                    ("Down again {alive} seconds after respawning. Wait for the team?", "Group up first, or take a route further away from the enemy.")),
    "respawn": (1, 60, "calm",
                ("复活了，先看一眼队友在哪。", "可以去和人多的一边会合，也可以先收附近安全的兵线。"),
                ("Back up. Check where your team is.", "Join the larger group, or collect a safe wave nearby first.")),
    "numbers_up": (2, 60, "excited",
                   ("对面比我们少 {n} 个人，现在是个机会。", "可以推塔或控视野，也可以先回城补装备。按 Tab 能看到他们的复活时间。"),
                   ("They are {n} players down. This is a window.", "Push a tower or take vision, or reset for items. Tab shows how long they stay dead.")),
    "numbers_up_bridge": (2, 60, "excited",
                          ("对面比我们少 {n} 个人，现在是个机会。", "可以一起往前推，也可以先清兵再吃恢复。按 Tab 能看到他们的复活时间。"),
                          ("They are {n} players down. This is a window.", "Push forward together, or clear the wave and pick up health. Tab shows how long they stay dead.")),
    "numbers_down": (3, 60, "urgent",
                     ("我们少 {n} 个人，先别急着接团。", "可以退到塔下清兵，也可以拉开距离等队友复活。"),
                     ("We are {n} players down. No rush to fight.", "Clear the wave under a tower, or keep your distance until your team is back.")),
    "multikill": (2, 20, "excited",
                  ("漂亮，{n} 连杀！看看附近还有没有人。", "状态好可以继续压，也可以先撤，战果已经拿到了。"),
                  ("Nice, {n} kills in a row! Check who is still around.", "Keep the pressure if you are healthy, or leave now and keep what you earned.")),
    "ultimate": (2, 0, "happy",
                 ("{level} 级，大招可以加点了。", "可以拿来抓落单的对手，也可以留着保护自己和队友。"),
                 ("Level {level}: your ultimate can be ranked up.", "Use it to catch someone alone, or keep it to protect yourself and your team.")),
    "skill_point": (1, 45, "playful",
                    ("有 {n} 个技能点还没加。", "可以加主力技能多打伤害，也可以加位移或保护技能站稳一点。"),
                    ("Unspent skill points: {n}.", "Rank your main damage ability, or the one that helps you move or survive.")),
    "gold": (2, 240, "sweet",
             ("手里有 {gold} 金还没花。", "可以找机会回城换成装备，也可以先推完这波兵线再走。"),
             ("You are carrying {gold} gold.", "Look for a chance to recall and spend it, or push this wave first and then go.")),
    "gold_bridge": (2, 240, "sweet",
                    ("手里有 {gold} 金还没花。", "这个模式阵亡后才能买。可以先想好买哪件，也可以留意什么时候换命不亏。"),
                    ("You are carrying {gold} gold.", "This mode only sells while you are dead. Plan the item now, or look for a trade that is worth it.")),
    "objective_ours": (2, 0, "happy",
                       ("我们拿下了{what}。", "可以趁势抱团推一路，也可以先把视野和装备补好。"),
                       ("We took {what}.", "Group up and push a lane with it, or restock vision and items first.")),
    "objective_theirs": (2, 0, "calm",
                         ("对面拿下了{what}。", "可以先清兵守塔，也可以到另一边换一点资源回来。"),
                         ("They took {what}.", "Clear waves and hold the towers, or trade for something on the other side.")),
    "inhibitor_ours": (2, 60, "excited",
                       ("对面掉了一座水晶。", "可以等超级兵一起压上去，也可以先去控下一条大龙或小龙。"),
                       ("Their inhibitor is down.", "Advance together with the super minions, or set up the next dragon or baron.")),
    "inhibitor_theirs": (2, 60, "calm",
                         ("我们掉了一座水晶。", "可以留一个人清超级兵，也可以五个人抱团找一次好机会。"),
                         ("We lost an inhibitor.", "Leave one player on the super minions, or stay grouped and look for one good fight.")),
    "farm": (1, 0, "calm",
             ("{minute} 分钟补刀 {cs}，每分钟 {rate} 个。", "只和自己上一局比。漏得多的是塔下兵，还是离线走动的时候？"),
             ("{cs} minions at {minute} minutes, {rate} per minute.", "Compare with your own last game. Were they lost under tower, or while you were roaming?")),
    "idle": (0, 0, "calm",
             ("局面平稳，抬头看一眼小地图。", "可以整理装备，也可以和队友确认下一处目标。"),
             ("It is quiet. Take a look at the minimap.", "Tidy up your items, or agree on the next target with your team.")),
    "end": (2, 0, "gentle",
            ("这局结束了，辛苦啦。复盘已经写好。", "可以现在看下局练什么，也可以先喝口水再来。"),
            ("Game over, good work. Your review is ready.", "See what to practise next, or get some water first.")),
}

OBJECTIVES = {
    "DragonKill": ("小龙", "the dragon"), "ElderDragon": ("远古巨龙", "the Elder Dragon"),
    "BaronKill": ("大龙", "Baron Nashor"), "HeraldKill": ("先锋", "the Rift Herald"),
}

# Post-match habits. Each one is measured by a number that the match summary contains.
HABITS = {
    "spend": ("rich_deaths", "攒到 3000 金之前，先把钱换成装备。", "Spend your gold before you reach 3000."),
    "regroup": ("short_lives", "复活后先数队友，再决定进场。", "After respawning, count your allies before going in."),
    "retreat": ("deaths", "团战前先找好一条退路。", "Find your way out before a fight starts."),
    "join": ("kp", "离队前先看一眼队友和下一处目标。", "Check your team and the next target before you leave the group."),
    "follow": ("kp", "开团前先选好要跟上的队友。", "Choose the ally you will follow before the fight."),
}


def language(value):
    return "en" if value == "en" else "zh"


def say(key, lang="zh", **facts):
    """Return line, explanation and tone."""
    _, _, tone, zh, en = CUES[key]
    line, why = en if lang == "en" else zh
    return line.format(**facts), why, tone


def objective(name, lang="zh"):
    return OBJECTIVES[name][lang == "en"]


def habit(key, lang="zh"):
    return HABITS[key][2 if lang == "en" else 1]
