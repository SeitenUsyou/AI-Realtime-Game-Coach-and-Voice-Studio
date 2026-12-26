"""English versions of messages the server can return. Chinese stays the source text."""
import re

ERRORS = {
    "该来源未启用": "This source is not enabled",
    "请通过 --model 启用 Ollama 模型": "Start with --model NAME to use an Ollama model",
    "需要配置本地模型": "Start with --model NAME to use an Ollama model",
    "局面已经变化，本次 AI 回复已丢弃": "The match has moved on, so this AI reply was dropped",
    "当前没有对局": "No match is running",
    "请选择与本机教练匹配的角色": "Choose a voice that the local coach knows",
    "未启用此操作": "This action is not enabled",
    "请从本机打开工作台，重启后请刷新页面": "Open the workbench on this computer. Refresh the page after a restart",
    "请求大小不正确": "The request has the wrong size",
    "请求应是 JSON 对象": "The request must be a JSON object",
    "请检查输入格式": "Please check the input format",
    "本机服务暂时不可用，请检查连接和语音包": "The local service is not available. Check the connection and voice packs",
    "请使用六个不同的字母或数字键": "Use six different letters or digits",
    "需要一个对局 JSON 对象": "A match JSON object is required",
    "对局时间应使用 mm:ss": "The match clock must look like mm:ss",
    "本机模型没有返回可用的建议": "The local model did not return a usable suggestion",
    "数据已过期或文件过大，等待新的一帧": "The data is stale or too large. Waiting for a new frame",
    "暂时读不到有效对局文件": "No valid match file yet",
    "请先打开副屏教练，或切换到演示模式": "Open the companion coach first, or switch to the demo",
    "需要一条对局记录": "A match record is required",
    "请按 击杀/阵亡/助攻 填写，例如 6/4/14": "Enter kills/deaths/assists, for example 6/4/14",
    "请选择小于 200,000 字的单局复盘": "Choose a single match report under 200,000 characters",
    "未识别复盘。可导入教练 v3 Markdown 或示例格式的 JSON": "Report not recognised. Import JSON in the sample format",
    "模型没有返回结构化复盘": "The model did not return a structured review",
    "复盘里还没有 AI 口播": "The review has no spoken line yet",
    "口播为空": "The spoken line is empty",
    "本地模型未返回可读的 JSON，请重试或改用本地规则": "The local model did not return readable JSON. Try again or use the built-in rules",
    "语速或情绪强度超出范围": "Speed or emotion strength is out of range",
    "台词长度应为 1–600 字": "The line must have 1 to 600 characters",
    "请输入具体的台词": "Please enter a line to read",
    "无法识别情绪": "Unknown mood",
    "未找到这组参考音": "This reference voice was not found",
    "随机种子无效": "Invalid seed",
    "情绪文件超出声库目录": "The emotion clip is outside the voice folder",
    "系统 WAV 仅在 Windows 可用。请使用浏览器试听或连接本地语音引擎": "System WAV export needs Windows. Use the browser preview or connect a local voice engine",
    "请点「新手指南」查看中文语音包安装步骤，也可先输入英文测试": "No Chinese voice is installed. Open the guide for the steps, or try an English line",
    "未能调用 Windows 离线语音，请检查语音包": "Windows speech failed. Check the installed voices",
    "上一段仍在合成，请稍候": "The previous take is still rendering",
    "请等待教练播报结束": "Wait until the coach has finished speaking",
    "请先启动本机 IndexTTS 兼容服务（9886）": "Start the local IndexTTS service on port 9886 first",
    "语音引擎返回了空录音": "The voice engine returned an empty recording",
    "本机服务响应过大": "The local service sent too much data",
    "本机服务格式不匹配": "The local service uses a different format",
    "请先打开本机副屏教练": "Open the companion coach first",
    "对局中优先使用教练播报，请在局外操作": "Do this outside a match",
    "暂时没有已结束的对局。可手动导入历史复盘": "No finished match yet. You can import one by hand",
    "教练未能保存设置": "The coach could not save the settings",
    "未能确认设置已同步，请检查教练端": "The settings could not be confirmed",
}
FIELDS = {"生命百分比": "Health", "队友人数": "Allies", "对手人数": "Enemies", "等级": "Level", "参团率": "Kill participation",
          "阵亡次数": "Deaths", "演示进度": "Demo step", "对局分钟": "Minutes", "补刀": "Minions"}


def error(message, lang):
    if lang != "en" or message.isascii():
        return message
    if message in ERRORS:
        return ERRORS[message]
    limit = re.fullmatch(r"(.+)应为 0 到 (\d+) 的整数", message)
    if limit:
        return f"{FIELDS.get(limit[1], 'This value')} must be a whole number from 0 to {limit[2]}"
    port = re.search(r"\d{4,5}", message)
    if port:
        return f"The local service on port {port[0]} is not available. Check that it is running"
    return "Please check the input"
