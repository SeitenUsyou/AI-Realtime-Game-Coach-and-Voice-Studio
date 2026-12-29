"""Personalized learning from known kits and public scoreboard transitions.
No screen analysis, casts, hidden cooldowns, position estimates or opponent account data.
"""
from collections import Counter
import re
import secrets

# Slot keys below are the canonical slots. A player's key remaps apply only to their own actions.
# Each line is a specific interaction, a response the player can choose and the reason to consider it.
PLAYS = {
    "Blitzcrank.Q":("钩子","小兵没了就侧移","机械飞爪会抓到第一个敌人，别站在残血兵正后方"),
    "Blitzcrank.E":("击飞","被拉近前尽量留好保命技能","抓到近身后还有强化普攻击飞，不能只看第一段"),
    "Blitzcrank.R":("沉默","近身前想好退路","沉默会打断你的施法计划，护盾也可能被破坏"),
    "Thresh.Q":("钩子","看抬手横移，避开钩子的直线","被勾后对方可以接近，再用厄运钟摆改变你的位置"),
    "Thresh.E":("打断","别沿直线交突进","厄运钟摆可能改变你的落点，先看出手方向"),
    "Nautilus.Q":("钩子","让小兵挡锚，别贴墙角","船锚也能勾地形接近，再用普攻定身"),
    "Nautilus.R":("击飞","被点名就和队友错开","深海冲击会沿路击飞，别把路径拉过后排"),
    "Pyke.Q":("钩子","看蓄力横移，借兵线挡钩","蓄力命中会拉近距离，随后要避开回程的魅影"),
    "Pyke.E":("控制","横穿出魅影和他的连线","回到他身边的魅影会眩晕路径上的敌人"),
    "Pyke.R":("收割","残血分开，避开十字中心","被斩杀可能让他再次施放，残血队友站一起风险更大"),
    "Morgana.Q":("禁锢","留一只健康小兵挡球","禁锢后容易接地面伤害，残血兵可能先被清掉"),
    "Morgana.E":("保护","黑盾出现时换目标或等盾消退","护盾存在时能抵挡限制效果，别把控制同时交掉"),
    "Lux.Q":("禁锢","横着躲，一个兵挡不住","光球能束缚两个目标，被定后容易接光圈和激光"),
    "Lux.R":("爆发","看见光线就横移","沿光束后退仍在直线上，被定身时更难躲开"),
    "Malphite.R":("强开","跟后排错开站，留侧移空间","群体击飞后容易接范围伤害，贴在一起会同时失去操作机会"),
    "Yasuo.Q":("击飞","看见旋风就预留横移空间","击飞可以接大招，兵线也能给他提供突进跳板"),
    "Yasuo.R":("连招","和队友错开，先躲击飞","友方击飞也能为他创造接大机会，别只看旋风"),
    "Yasuo.W":("防反","看见风墙就换角度","飞行道具会被挡住，别对着墙交主要伤害"),
    "Yone.R":("强开","离开狭长预警区，往侧面走","直线上的多人会被聚到一起，队友跟进很容易"),
    "Leona.E":("强开","别靠兵挡，横向拉开","穿过小兵也能贴近英雄，容易接眩晕"),
    "Leona.R":("强开","先出日光中心，别和后排重叠","中心区域有眩晕，边缘减速也可能接后续控制"),
    "Leona.Q":("控制","和她保持普攻距离以外的空间","冲到身边后可以接强化普攻眩晕"),
    "Amumu.Q":("突进","离残血小兵和他拉开一点","绷带能借前排靠近，后续范围控制更危险"),
    "Amumu.R":("强开","错开他的进场落点","范围眩晕容易接第二轮控制，需要有人留在外圈"),
    "JarvanIV.E":("连招","离开他和旗子的连线","接巨龙撞击时这条线会击飞，往两侧走比直退更稳"),
    "JarvanIV.Q":("连招","看军旗，横向躲冲锋","长枪连上军旗就能把沿途的人挑飞"),
    "JarvanIV.R":("强开","别把全队挤进同一个地形圈","被困住后要面对连续范围伤害，留好可穿墙位移"),
    "Vi.Q":("突进","看蓄力先往侧面走","冲拳碰到英雄能接近和击退，贴墙时更难横移"),
    "Vi.R":("强开","被锁定时绕开队友","大招会追击目标，队友挤在路径上也会被推开"),
    "Ahri.E":("魅惑","隔兵斜移，别给直线角度","魅惑中容易吃到两段宝珠，草边尤其要留余地"),
    "Ashe.R":("控制","留意直线箭道，错开队友","大箭命中英雄后会波及周围，别低估远距离先手"),
    "Zed.R":("爆发","盯身后落点，保留反打手段","印记期间的后续伤害很关键，注意分身交叉角度"),
    "Fizz.R":("爆发","躲鱼要横移，被挂就散开","鲨鱼会波及附近队友，往人群中退容易连累后排"),
    "Fizz.E":("突进","等落地再交关键控制","撑杆过程中无法选中，注意落点的范围减速"),
    "Veigar.E":("控制","不撞笼边，圈内找空位","穿过边缘会眩晕，圈内仍可以小步避开落点"),
    "Veigar.R":("爆发","残血就拉开施法距离","你的生命值越低，终极技能收尾越危险"),
    "Annie.R":("爆发","有眩晕标记时分散站位","提伯斯落点能接范围眩晕，别和队友凑成一团"),
    "Jinx.E":("封路","预留从夹子侧边退出的位置","被定住会给她更长的安全输出时间"),
    "Jinx.R":("收割","残血时离交战中心远一点","火箭碰到英雄会爆炸，第一排队友不能完全挡住溅射"),
    "Soraka.E":("沉默","马上走出沉默区域","停留太久还可能被定身，先走再考虑交技能"),
    "Vladimir.R":("爆发","染上印记先拉开","被标记期间还要防后续增伤，别和更多队友叠在一起"),
    "Garen.Q":("沉默","看加速提前拉开，别等沉默","被贴住后无法及时施法，容易接上旋转和大招"),
    "Garen.R":("收割","血量低时别和他硬换","缺失生命值越多，近身收尾的威胁越高"),
    "Alistar.W":("连招","给自己留侧面退路","顶到身边可能接大地粉碎，别和队友叠在一起"),
    "Rakan.W":("击飞","向落点的侧面移动","群体击飞能给队友争取跟进时间"),
    "Diana.R":("强开","和队友错开，别挤在她身边","拉到多人会提高后续范围伤害，留位移出圈"),
    "Orianna.R":("强开","优先看球的位置，别只看发条","冲击波以球为中心，球也能跟着突进英雄进场"),
    "Seraphine.R":("连招","离开双方前排连成的直线","音波碰到英雄还能延长，站在队友正后方也有风险"),
    "MissFortune.R":("爆发","从弹幕侧边退出","直着后退可能吃到多波，能安全打断时再考虑打断"),
    "Katarina.R":("爆发","保留能打断引导的硬控","只减速不能打断，离开伤害区域也是选择"),
    "Neeko.E":("禁锢","别沿兵线站，向侧面移","穿过敌人后藤蔓会强化，第一排小兵挡不住"),
    "Jax.E":("控制","先停普攻，走出眩晕范围","反击风暴能闪避普通攻击，结束时还会眩晕"),
    "Pantheon.W":("突进","离开跳盾距离再换血","定点跳近能接眩晕，原地横移未必足够"),
    "Malzahar.R":("压制","先保持距离，留队友在旁边","被压制时很难自救，队友可考虑打断引导"),
    "Varus.R":("控制","队友中锁链时主动拉开","禁锢可以继续蔓延，向同一方向跑更难散开"),
    "Sona.R":("控制","别和前排站成一直线","直线控制可以穿过多人，侧面能留退路"),
    "Nami.Q":("控制","从泡泡落点侧边走","被减速或禁锢后更难离开水泡范围"),
    "Braum.R":("击飞","错开裂隙的直线路径","第一段控制和后续减速会给敌方跟进机会"),
    "Brand.R":("爆发","别挤在兵线和队友中间","火焰可以在附近目标间弹跳，分开能减少连锁伤害"),
    "Kennen.R":("强开","和队友分开，给退路留空间","范围伤害会叠加标记，停留太久容易被晕"),
    "Rell.W":("强开","错开落点，和后排拉一点距离","落地击飞可以接大招聚人"),
    "MonkeyKing.R":("击飞","留意第二次转身进场","旋转击飞后仍有再次开团的可能，别急着抱团追"),
    "Zac.E":("强开","看落地预警，往两侧散开","远距离跳入后能接范围控制"),
    "Akali.E":("突进","躲手里剑，挂上标记就靠近队友","命中后能追击，走直线跑远未必能脱身"),
    "Kaisa.W":("消耗","避开长直线，利用小兵挡弹","被标记后要留意她跟进的距离"),
    "Skarner.R":("压制","和队友分散，避开正前方","被拖走后队友难以接应，先留脱身空间"),
    "Fiddlesticks.R":("强开","草边分散站，留打断给引导","缺视野的角度容易吃到范围恐惧，别一个人进草"),
    "Lissandra.R":("控制","别独自进入她的近身范围","单体控制和自保两种用法都要考虑"),
    "Jhin.W":("禁锢","被打到后注意远处的细线","带标记时更怕被定住，不必沿着兵线后退"),
    "Xerath.E":("控制","近身前先骗出眩晕球","远距离命中控制时间更长，可以借小兵挡球"),
    "Ezreal.E":("位移","先观察跳跃落点再交控制","预留一段追击手段，避免技能全打在起点"),
    "Poppy.W":("反突进","看到圆圈先别用突进硬过","位移可能被拦下，步行调整角度或等圈消失"),
    "Vayne.E":("控制","别贴墙换血","被击退撞到地形还会被晕，背后给自己留空"),
    "Zyra.E":("禁锢","斜着离开藤蔓路径","藤蔓能穿过兵线，不要只躲在小兵背后"),
    "Caitlyn.W":("封路","绕开夹子，留意控制后的脚下","被禁锢后容易再踩夹，给她额外输出机会"),
    "Yone.Q":("击飞","看蓄风后往侧面走","强化突进沿路击飞，别和队友站成一排"),
}

# When we lack a reviewed interaction, report the actual skill's name and a
# conservative drill based on the local description, not an inferred cast or combo.
def _plan(cid,key,desc):
    reviewed=PLAYS.get(cid+"."+key)
    if reviewed:return reviewed
    for pattern,kind,how,why in [
        ("击飞|击退|拉向|拽向","击飞","给侧面留退路","位移控制可能把你和队友分开"),
        ("压制|眩晕|晕眩|禁锢|魅惑|恐惧|嘲讽|变形|睡眠","控制","先保持间距，再看进场机会","被控制后更容易吃到后续伤害"),
        ("冲刺|跃向|突进|跳向|瞬移|闪烁","突进","留一段距离，看清落点","进场位置变了，直线后退未必安全"),
        ("斩杀|已损失生命|额外魔法伤害|致命一击","爆发","换血时留退路，残血少逗留","对方有机会在你低血量时接上伤害"),
        ("护盾|治疗|回复生命|无敌","保护","先试探，再决定是否继续换血","对方有保护或续航手段，第一轮伤害未必够"),
        ("减速|缚地","限制","走位时给自己留侧路","移动受限时容易被跟上第二个技能")]:
        if re.search(pattern,desc):return kind,how,why
    return "留意","先看技能范围，留一条退路","这招没有专门对策，可以从副屏查看原技能说明"

def kit(data,cid):
    rows=[]
    for k,item in zip("QWER",(data.champs.get(cid) or {}).get("s",[])):
        name=item.get("n","")
        if not name:continue
        desc=re.sub(r"<[^<>]{1,100}>","",str(item.get("d","")))
        kind,how,why=_plan(cid,k,desc)
        rows.append(dict(slot=k,name=name,kind=kind,how=how,why=why,info=desc[:380],specific=cid+"."+k in PLAYS))
    return rows

def clean_marks(data,marks):
    if type(marks) is not dict:return {}
    out={}
    for cid,slots in marks.items():
        if type(slots) is list and cid in data.champs:
            keep=[row["slot"] for row in kit(data,cid) if row["slot"] in slots]
            if keep:out[cid]=keep
    return out

# Mechanical opportunity, not a fixed hero tier list.
AIR=set("Malphite Alistar Ornn Nami Yasuo Yone JarvanIV Zac Sion Rakan Nautilus Rell Gragas Vi MonkeyKing Janna Blitzcrank Chogath Braum".split())
OPEN=set("Amumu Malphite Sejuani JarvanIV Zac Leona Nautilus Rakan Rell Alistar Ornn Sion Galio Maokai Vi Kennen Diana Hecarim Neeko Skarner MonkeyKing".split())
CATCH=set("Ahri Ashe Morgana Blitzcrank Thresh Pyke Lux Zyra Elise Veigar Varus Annie Lissandra Seraphine Malzahar".split())
PEEL=set("Lulu Janna Milio Braum Zilean Nami Renata Soraka Morgana Taric Alistar TahmKench Shen Galio Karma Thresh".split())
DIVE=set("Yone Yasuo Camille Irelia Samira Diana Vi Fizz Akali Zed Katarina Riven Kaisa Viego MasterYi Leblanc Ekko Talon".split())
BURST=set("Akali Zed Leblanc Katarina Diana Talon Fizz Veigar Syndra Annie Rengar Khazix Qiyana Vex Lux".split())
IMMOBILE=set("Jinx Jhin Ashe KogMaw MissFortune Xerath Varus Aphelios Veigar Lux Velkoz Karthus Viktor Brand".split())
CLOSE=set("Darius Garen Illaoi Nasus Sett Mordekaiser Olaf".split())
PRIORITY={"强开":9,"击飞":8,"钩子":9,"连招":8,"控制":8,"禁锢":8,"沉默":7,"压制":9,"魅惑":8,"突进":6,
          "反突进":5,"爆发":7,"收割":6,"消耗":4,"打断":6,"保护":4,"防反":5,"位移":3,"封路":4,"限制":5}
# Role and slot combinations based on player choice, never inferred for the Howling Abyss.
LANES={"top":"上路","jungle":"打野","mid":"中路","bottom":"下路","support":"辅助"}
LANE_FRIENDS={"top":("jungle",),"jungle":("mid","support","top","bottom"),"mid":("jungle","support"),
              "bottom":("support",),"support":("bottom",)}
LANE_TIPS={
 "top":"先看兵线能不能接，别为配合丢掉塔下的一大波兵。",
 "jungle":"先看队友线权和控制距离，没有跟进就考虑换一侧。",
 "mid":"先处理兵线，再跟队友一起往河道靠。",
 "bottom":"站在辅助能接应的位置，别越过兵线追人。",
 "support":"先看下路搭档跟不跟得上，再决定开团还是回头保护。"}

def hero_name(data,player):
    ch=data.champs.get(player["id"],{})
    return {"Fizz":"小鱼人","Blitzcrank":"机器人","Malphite":"石头人","MissFortune":"女枪","Vladimir":"吸血鬼","Orianna":"发条","Chogath":"大虫子","MonkeyKing":"猴子","Nautilus":"泰坦","JarvanIV":"皇子"}.get(player["id"]) or ch.get("t") or ch.get("n") or "该英雄"

def level_notice(data,player,lead=0):
    name=hero_name(data,player)
    if lead>0:
        gap=("零","一","两","三","四","五","六","七","八","九","十")
        return name+"比你高"+(gap[lead] if lead<len(gap) else str(lead))+"级。"
    return name+("六级了" if player.get("level")==6 else "过六级了")+"，防大招。"

def tag(data,cid):
    tags=data.champs.get(cid,{}).get("tags",[])
    return tags[0] if tags else ""

# Entry signal, response and a fallback are separate. No assumption the spell is learned or available.
SETUPS={
 "Malphite":("等六级后的击飞","大招没撞到人就先退，别穿过前排追人"),
 "Nautilus":("等钩子拉中或大招击飞","钩到墙时先看距离，别把位移当作控住人"),
 "Leona":("等日女控到人","剑没指到人就别压上去，站在能接伤害的距离"),
 "Blitzcrank":("等钩子把人拉回","钩空先拉开，钩来前排也要留意反开"),
 "Thresh":("等钩子命中","钩空先收，撤退时留意身后的灯笼"),
 "Morgana":("等暗之禁锢命中","盾是保护手段，别因为有盾就单独深入"),
 "Lux":("等光之束缚命中","没禁锢到人就拉开，别顺着技能方向追进人群"),
 "Ahri":("等魅惑命中","魅惑落空时保留位移，别跟着追进对方阵型"),
 "Ashe":("等冰箭晕住目标","远处命中也要先看能否接上，够不到就留在队伍里"),
 "Amumu":("等木木控住一群人","没跟上第一段绷带就等下一次控制"),
 "Vi":("先看蔚的落点","她的突进距离很远，别为了跟进冲过对方前排"),
 "JarvanIV":("等皇子挑飞后","先看环形地形和出口，别让自己被隔在外面"),
 "Zac":("等扎克落地击飞","落点太深就守住接应距离，别追着跳进去"),
 "Rakan":("等洛抬到人","第一下没控住时留在他能回来的位置"),
 "Alistar":("先看牛头顶向哪里","把人顶远时先停手，等落点再接伤害"),
}
PROTECT={
 "Soraka":("被追时","往她的沉默区侧边退，别把人引到她脸上","结界能限制追击者施法，错开身位能保住治疗距离"),
 "Nami":("看到水泡命中","再接伤害，水泡落空就退回她身侧","对手追进来时沿海浪方向拉开，别离开她能接应的范围"),
 "Lulu":("对手贴脸时","靠近璐璐，看到变羊或击飞再回头打","她也可能把技能用来加速，别预设一定有变羊"),
 "Janna":("有人突进时","往风女一侧退，等吹起再补伤害","大招可能把敌人吹离射程，不要盲目追出去"),
 "Braum":("看到布隆的被动印记","在安全距离普攻同一个人，够不到别追","队友普攻能帮忙触发眩晕，分散打会浪费这次控制"),
 "Milio":("看到米利欧的火圈","尽量在圈内换血，不出圈追人","利用增加的普攻距离，脚下仍要避开范围控制"),
 "Renata":("对方扎堆时","先等烈娜塔控到人，再从侧边接伤害","W 的保护有时间限制，别为了等它硬扛"),
 "Zilean":("看到第一颗炸弹","等第二颗晕住人再上，没晕就撤","复活也需要有人接应，别冲进没人能支援的位置"),
}
def synergy(data,me,friend,keys,assignment):
    mine,cid=me["id"],friend["id"]
    front=mine in OPEN or tag(data,mine)=="Tank"
    carry=tag(data,mine) in ("Mage","Marksman")
    name=hero_name(data,friend)
    signal,backup=SETUPS.get(cid,("等队友控住人","第一段控制落空就先收，等下一轮"))
    if mine=="Yasuo" and cid in AIR:
        fit,when,how,why=12,("等石头人大招命中" if cid=="Malphite" else "确认对手被击飞"),"六级后看击飞落点接大，别飞进孤立的位置","队友的击飞也能给狂风绝息斩创造机会。" + backup
    elif cid=="Yasuo" and mine in AIR:
        fit,when,how,why=12,"等亚索能跟上","优先找能击飞的角度，别在他够不到的距离先开","击飞可以给他的狂风绝息斩提供落点"
    elif mine=="Orianna" and cid in OPEN:
        fit,when,how,why=11,"看他准备进场","先把球交给他，确认球的位置再考虑拉大","带球入场能扩大威胁，但超过距离球会回来"
    elif cid=="Orianna" and mine in OPEN:
        fit,when,how,why=11,"等球到身上","看球的位置再进，别冲出发条的接应范围","你的落点也是她的技能中心"
    elif mine=="MissFortune" and cid in OPEN|CATCH:
        fit,when,how,why=11,signal,"侧面找弹幕角度，等打断技能交过再考虑开大","弹幕需要引导，先手控制能争取更多输出时间"
    elif mine=="Vladimir" and cid in OPEN|CATCH:
        fit,when,how,why=11,signal,"从侧面跟进，血池留着躲反手","先手能帮你近身。"+backup
    elif cid in PROTECT:
        fit=9 if carry or mine in DIVE else 8
        when,how,why=PROTECT[cid]
    elif cid in OPEN and not front:
        fit,when,how,why=10,signal,("站在前排身后，先打够得到的人" if carry else "从侧面接伤害，没控住就别深追"),"先确认跟进距离，可以少吃一轮反打。"+backup
    elif cid in PEEL and (carry or mine in DIVE):
        fit,when,how,why=9,"对手突进时","往他能保护的方向拉，别自己跑散","留在保护范围内，能多争取一次输出机会"
    elif front and (tag(data,cid) in ("Marksman","Mage") or cid in BURST):
        fit,when,how,why=10,"看他输出距离","他跟得上再开，有人切入就回头保护","把对手留在队友射程里，比把阵型拉散更有用"
    elif cid in CATCH:
        fit,when,how,why=9,signal,"再跟伤害，有控制可以错开交","错开控制能延长限制时间。"+backup
    elif mine in PEEL and tag(data,cid)=="Marksman":
        fit,when,how,why=10,"对手想切后排时","留一手保护给他，别离开他的输出范围","保护和控制可以换来持续输出时间"
    elif mine in DIVE and cid in DIVE|BURST:
        fit,when,how,why=8,"等他吸引第一波注意","从另一个角度跟同一目标，保留退路","两人同时被一个控制命中会很难撤出"
    elif cid=="Jinx":
        fit,when,how,why=7,"有机会一起收掉残血时","打她够得到的目标，别跟着加速追太深","金克丝参与击杀后能加速，先帮她挡住追兵，再看能否继续"
    elif carry:
        fit,when,how,why=5,"双方试探时","错开站位打同一个目标，别叠在一起","保持不同角度能减少同时吃到控制的机会"
    else:
        fit,when,how,why=5,"他能接应时","一起试探，留个撤回队伍的角度","不要为了追同一个目标把两个人都留在前面"
    lane=assignment.get(mine)
    friend_lane=assignment.get(cid)
    if lane in LANES:
        if friend_lane in LANE_FRIENDS[lane]:
            fit+=9 if lane in ("bottom","support") else 4
        if friend_lane in LANES:name=LANES[friend_lane]+"的"+name
        why=why.rstrip("。")+"。"+LANE_TIPS[lane]
    # A keyboard remap never changes the enemy skill name. Give our own actual shortcut only when known.
    if mine=="Vladimir" and "血池" in how and keys.get("W"):
        why+="。血池按键 "+str(keys["W"])[:8]
    return dict(id=cid,name=name,when=when,how=how,why=why,fit=fit,dead=bool(friend.get("dead")))

def risk(data,me,p,marks,others,score,keys):
    cid=p["id"]
    mine=me["id"]
    fragile=mine in IMMOBILE or tag(data,mine) in ("Mage","Marksman","Support")
    melee=data.champs.get(mine,{}).get("range",0)<350
    def weight(row):
        kind,key=row["kind"],row["slot"]
        value=PRIORITY.get(kind,2)+(3 if row["specific"] else 0)
        if key=="R" and p.get("level",0)<6:value-=3
        if fragile and kind in {"突进","钩子","爆发","收割","强开"}:value+=4
        if mine in DIVE and kind in {"反突进","沉默","禁锢","控制","压制"}:value+=4
        if melee and kind in {"封路","限制","消耗","控制"}:value+=2
        if mine in CLOSE and cid in ("Vayne","Janna","Ashe","Anivia"):value+=3
        if (mine=="Katarina" or mine=="MissFortune") and kind in {"击飞","魅惑","沉默","压制","打断"}:value+=4
        if key in marks:value+=60
        return value
    choices=kit(data,cid)
    if not choices:return None
    row=max(choices,key=weight)
    follow=""
    kind=row["kind"]
    if cid in AIR and "Yasuo" in others:
        follow="击飞后还要防亚索接大，别站成一团"
    elif cid in OPEN and "Orianna" in others:
        follow="看发条球有没有跟着进场，别站在球旁边"
    elif kind in {"强开","击飞","钩子","控制","禁锢","魅惑","压制","连招"}:
        nxt=next((k for k in sorted(others) if k in BURST),None)
        if nxt:follow="还要防"+hero_name(data,{"id":nxt})+"补爆发，别沿同一直线撤"
    elif cid in DIVE|BURST and fragile:
        follow="你在后排时别脱离保护，先选好往队友撤的方向"
    if not follow:
        if mine in DIVE:follow="先看这招的出手方向，再决定要不要进场"
        elif melee:follow="贴近前先找退路，第一轮没机会就等下一轮"
        elif fragile:follow="与前排错位，留在队友能接应的距离"
        else:follow="控制可以留一段给冲向队友的人"
    short=row["how"]
    if mine=="Vladimir" and kind in {"禁锢","突进","钩子","魅惑","强开","沉默","控制","连招"}:
        follow+="。可以预留血池，在控制命中前避开"
        if keys.get("W"):follow+="（"+str(keys["W"])[:8]+"）"
    rank=weight(row)+min(5,max(0,p.get('k',0)-p.get('d',0)))+min(4,max(0,p.get("level",0)-me.get("level",0)))
    if score and score["rate"]>=60:rank+=3
    return dict(id=cid,name=hero_name(data,p),slot=row["slot"],skill=row["name"],kind=kind,short=short,
                why=row["why"],follow=follow,marked=row["slot"] in marks,rank=rank,dead=bool(p.get("dead")),
                specific=row["specific"],level=p.get("level",0))

def _unique(team,data):
    counts=Counter(p.get("id") for p in team)
    return [p for p in team if p.get("id") in data.champs and counts[p["id"]]==1 and not p.get("is_me")]

def _summary(choices,side,scores):
    result=[]
    for up in (True,False):
        pool=[r for r in choices if r['id'] in scores and
              (scores[r['id']]["rate"]>=60 if up else scores[r['id']]["rate"]<=40)]
        if not pool:continue
        row=max(pool,key=lambda r:((1 if up else -1)*scores[r['id']]["rate"],scores[r['id']]["n"],r.get('fit',r.get('rank',0))))
        stats=scores[row["id"]]
        label=("我方" if side=="ally" else "敌方")+("近期胜率较高" if up else "近期胜率偏低")
        key=side+("_up" if up else "_down")
        if side=='ally':
            how=(row["when"]+"，"+row["how"]) if up else "先确认能互相接应。"+row["how"]
            detail=row["why"]
        else:
            how=("先防"+row["skill"]+"，"+row["short"]) if up else "别只看战绩，"+row["skill"]+"仍要防。"+row["short"]
            detail=row["why"]+"。"+row["follow"]
        result.append(dict(detail=detail,dead=row["dead"],type=key,id=row["id"],label=label,name=row["name"],n=stats["n"],w=stats["w"],
            rate=stats["rate"],ratio=stats.get("ratio"),recent=f"近{stats['n']}场{stats['w']}胜",how=how))
    return result

class Planner:
    def __init__(self,data):
        self.data=data
        self.reset()
    def reset(self,match=None):
        self.match=match
        self.token=secrets.token_hex(12)
        self.seen=set()
        self.last=-100
        self.last_t=-1
        self.previous={}
        self.pending=None
        self.drill=None
        self.last_drill={}
        self.six_notice=-100.
        self.board={}
        self.since=None
        self.loaded_at=-100.
        self.form={}
        self.stamp=None

    def update(self,s,pins,results,lanes,keys):
        t=s['t']
        if self.match!=s.get("sig") or t<self.last_t-5:self.reset(s.get("sig"))
        if self.since is None:self.since=t
        me=s['me']
        enemies=_unique(s['enemies'],self.data)
        friends=_unique(s['allies'],self.data)
        lanes=lanes if s.get("mode")=="CLASSIC" else {}
        self.last_t=t
        stamp=(me.get("id"),me.get("level"),tuple((p["id"],bool(p.get("dead")),p.get("level",0),p.get("k",0),
                p.get("d",0),p.get("is_me")) for p in friends+enemies),len(friends),str(pins),str(results),str(lanes),str(keys))
        if stamp==self.stamp:return self.board
        others={p["id"] for p in enemies if not p.get('dead')}
        party=[synergy(self.data,me,p,keys,lanes) for p in friends]
        risks=[risk(self.data,me,p,pins.get(p["id"],[]),others-{p["id"]},results.get(p["id"]),keys) for p in enemies]
        risks=sorted((r for r in risks if r),key=lambda r:(r["dead"],-r["rank"],r["id"]))
        def score(p):
            recent=results.get(p["id"],{})
            return (p["fit"]+(2 if recent.get("rate",0)>=60 else 0),recent.get("rate",0),p["id"])
        active={p["id"] for p in friends if not p.get("dead")}
        ordered=sorted(party,key=score,reverse=True)
        partner=next((p for p in ordered if p["id"] in active),None)
        categories=_summary(party,"ally",results)+_summary(risks,"enemy",results)
        levels={r["id"]:r["level"] for r in risks if not r["dead"]}
        crossed=[r for r in risks if r["id"] in levels and self.previous.get(r["id"],10)<6<=r["level"] and
                 r["id"] not in ("Elise","Nidalee","Jayce","Udyr","Karma") and (r["marked"] or r["rank"]>=10)]
        self.previous=levels
        if self.pending and self.pending["id"] not in levels:self.pending=None
        if crossed:
            r=crossed[0]
            ult=next((row for row in kit(self.data,r["id"]) if row["slot"]=="R"),None)
            if ult:
                self.pending=dict(id=r["id"],champ=r["name"],kind="six",at=t,
                    text=level_notice(self.data,r))
        options=[dict(id=p["id"],name=hero_name(self.data,p),choices=kit(self.data,p["id"]),
                      marked=list(pins.get(p["id"],[]))) for p in enemies]
        self.board=dict(session=self.token,partner=partner,partners=ordered,risks=risks,form=categories,choices=options,
                        lane=LANES.get(lanes.get(me["id"]),""),covered=len(results))
        self.stamp=stamp
        return self.board

    def drill_line(self,s,fighting):
        """A newly marked difficulty or an observed return to play, never a guessed cast."""
        x=self.drill
        t=s["t"]
        if not x:return None
        cid,slot,at,why=x
        row=next((r for r in self.board.get("choices",[]) if r["id"]==cid and slot in r["marked"]),None)
        alive=any(p["id"]==cid and not p.get("dead") for p in s["enemies"])
        if not row or not alive or t<at or t-at>12 or s["me"].get("dead"):
            self.drill=None
            return None
        if fighting or t-at<2 or t-self.last_drill.get((cid,slot),-180)<90:return None
        move=next((r for r in row["choices"] if r["slot"]==slot),None)
        if not move:return None
        return dict(id=cid,slot=slot,text=why+row["name"]+"的"+move["name"]+"，"+move["how"]+"。")

    def danger_line(self,s):
        x=self.pending
        if not x or not 0<=s["t"]-x["at"]<=7 or s["me"].get("dead"):return None
        if not any(p["id"]==x["id"] and not p.get("dead") for p in s["enemies"]):return None
        return x

    def line(self,s,fighting,freq):
        t=s["t"]
        if (not self.board or self.since is None or self.since>60 or s["me"].get("dead") or fighting
                or not 10<=t<=70 or t-self.last<{"少":16,"多":8}.get(freq,11)):return None
        rows={r['type']:r for r in self.board["form"]}
        def record(r):
            return r["name"]+f"近{r['n']}场{r['w']}胜"
        p=self.board["partner"]
        if p and "partner" not in self.seen:
            up=rows.get("ally_up")
            lead=("我方"+record(up)+"。" if up and p["id"]==up["id"] else "")
            return dict(key="partner",form=bool(lead),text=lead+"配合"+p["name"]+"，"+p["when"]+"，"+p["how"]+"。",id=p["id"])
        if freq=="少":return None
        foe=rows.get("enemy_up")
        if foe and not foe["dead"] and "enemy_up" not in self.seen:
            return dict(key="enemy_up",form=True,text="对面"+record(foe)+"，"+foe["how"]+"。",id=foe["id"])
        up=rows.get("ally_up")
        if up and not up["dead"] and up["id"]!=(p or {}).get("id") and "ally_up" not in self.seen:
            return dict(key="ally_up",form=True,text="我方"+record(up)+"，"+up["how"]+"。",id=up["id"])
        if "low" not in self.seen:
            weak=[side+record(rows[key]) for side,key in (("我方","ally_down"),("对面","enemy_down")) if key in rows and not rows[key]["dead"]]
            if weak:
                return dict(key="low",form=True,text="，".join(weak)+"。给队友留退路，也别轻敌。",id="")
        return None
    def ack(self,item,t):
        self.last=t
        self.seen.add(item["key"])
        if item["key"]=="partner" and any(x["type"]=="ally_up" and x["id"]==item["id"] for x in self.board.get("form",[])):
            self.seen.add("ally_up")
