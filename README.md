<p align="right"><b>English</b> · <a href="README.zh-CN.md">中文</a></p>

<p align="center"><img src="web/mark.svg" width="88" alt="Logo: an orange cat with a headset"></p>

<h1 align="center">AI Realtime Game Coach &amp; Voice Studio</h1>

<p align="center"><b>One short cue in your headset. The reason on a second screen. One habit for the next match.</b><br>
Windows companion for League of Legends · Chinese Hex Coach · English and Chinese voice workbench</p>

<p align="center">
<a href="https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/actions/workflows/check.yml"><img src="https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/actions/workflows/check.yml/badge.svg" alt="Tests"></a>
<a href="https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest"><img src="https://img.shields.io/github/v/release/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio" alt="Latest release"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT license"></a>
</p>

<p align="center">
<a href="https://seitenusyou.github.io/AI-Realtime-Game-Coach-and-Voice-Studio/?lang=en"><b>▶ Try it in your browser</b></a> ·
<a href="https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest/download/AI-Game-Coach-Windows.zip"><b>Download for Windows</b></a> ·
<a href="docs/start.en.md">Beginner guide</a> ·
<a href="docs/manual.en.md">Full manual</a>
</p>

## Why I built this

After nearly a decade away from MOBAs, I got flamed in my first match back. I wanted someone patient beside me. When three augments come up, help me read them. When I have a moment to look over, explain the trade-offs.

Hex Coach is the Chinese-language companion for ARAM Mayhem. Public release 0.6.1 brings the 3.8.2 r12.2 coach to Windows. **Read cards locally and browse the champion handbook without signing in.** Connect your own services if you want AI answers or a character voice.

![A simulated three-card choice and the manual confirmation controls in Hex Coach](docs/hex.png)

*The screenshot uses synthetic match data from a browser test. The online demo shows the separate bilingual workbench.*

## Your first match

1. Extract the complete Windows 10 or 11 x64 ZIP. Launch **01-启动海斗.cmd**. Check the capture notice and open Settings → Capture & display (设置 → 截图与显示).
2. In ARAM Mayhem, wait until all three cards are visible and press **F7**. Check the names. Make your own choice in the game, then click the matching card in the coach to record it. Click it again to undo. The coach sends no game input.
3. For AI replies, connect your own client under 设置 → 账号登录 and enable AI answers. Press **F6** to ask. Read the short cue first and the reasoning when you have time. **F8** toggles audio. You can select a device and volume.
4. For a simulated match, recording and the bilingual voice studio, open **05-打开工作台.cmd**. Both entry points work independently.

## Know what to watch for

Playing Vladimir with Malphite? Follow from the side when his ultimate connects. Hold Sanguine Pool for the counterattack. If he misses, reset. Facing Lux? Her binding can catch two targets, so one minion won't cover you.

Open 实战 → 阵容与难点 for setups, fallback plans and enemy combos. In 标记难点, select a skill to prioritize the next time you face it. The public coach uses visible match state and bundled skill descriptions. It does not query other players' histories or claim to know enemy cooldowns.

If you use Codex, choose a separate model and reasoning effort for each room in 设置 → 回答与连接. The list comes from the signed-in client. Changes take effect on the next new turn. Match sync is silent. Turn the optional roster briefing off under 语音输出.

## Separate conversations for each character

In 设置 → 回答与连接, open 绑定局内对话 to reserve a match thread. Select 连接局外对话 for a second thread. The lobby can follow the match character or use a different one. Switching back restores the saved ID without resending the character brief. A new character starts with a blank target. If older bindings overlap, assign a new ID or remove the extra local binding. The original thread stays intact.

Level warnings use one sentence. The enemy-alert switch also mutes level, item and respawn notices. You can still read the matchup advice on the second screen.

## Screenshots and costs

| Action | What happens |
| --- | --- |
| First launch | AI answers, automatic questions and local screenshot retention start off. F7 captures the game view for local card recognition. |
| Enable AI | **The default image setting sends the game window at native resolution.** Manual questions and image-enabled automatic requests can expose player names or chat to the selected service. Switch to cards only or text only in settings. |
| Link conversations | Reserve separate idle chats for the match and lobby. Confirm before sending a role. If you enable event analysis, relevant text and in-game replies go into the lobby history. |
| Cloud speech | Keys are saved in Windows Credential Manager by default. Approve paid speech separately. Remembered approvals resume after restart and end at a role change. Local captions are available. Private personas, voice samples, weights and provider credits are excluded. |

The app runs locally and can contact external services for the features you choose. See [data handling](SECURITY.md) and the [Hex Coach manual](docs/manual.en.md) before connecting. Practise the controls outside a live match. This is an unsigned build. Compare the files with `SHA256SUMS.txt` on the release page.

## Development

```powershell
python -m pip install -r requirements-hex.txt
python run.py --hex
```

For Hex Coach use Windows x64 with Python 3.11 or 3.13. Run the bilingual workbench separately with `python run.py --studio`. See [integration notes](docs/connect.en.md), [changes](CHANGELOG.md) and [contributing](CONTRIBUTING.md). This release focuses on ARAM Mayhem and excludes ranked coaching.

## Scope

Code is available under the [MIT license](LICENSE). Game data, trademarks, external models and audio remain subject to their respective terms. Check [Riot's developer policies](https://developer.riotgames.com/docs/lol) before live use or distribution. This project makes no claim of product approval.

AI Realtime Game Coach & Voice Studio isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games, and all associated properties are trademarks or registered trademarks of Riot Games, Inc.
