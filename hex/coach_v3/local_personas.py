"""Short local topic introductions. Personal role documents never ship."""
TOPICS=("游戏","科技","科学","生活")
ROLES={
    'claude': '策士',
    'gpt': '参谋',
    'grok': '锐眼',
    'gemini': '向导',
    'deepseek': '复盘员',
    'qwen': '搭档',
    'kimi': '哨兵',
}

def intro(role,item,num,heat=0):
    lead=("分享一个短消息。","换个话题。","还有一条新发现。")[num%3]
    return lead,"你想接着聊哪一点？"

def reply(role,item,answer,turn):
    return "这条的出处在卡片里。想聊得更深入，可以把问题发给已连接的对话。"
