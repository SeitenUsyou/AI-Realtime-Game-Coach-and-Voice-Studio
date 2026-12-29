# Security · 安全

**Supported version:** the latest release.

**Report a problem privately** through [GitHub security advisories](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/security/advisories/new). Please do not open a public issue for something that could harm users. This is a small project, so expect an answer within about a week.

## Hex Coach · 海斗 01

- The Windows client serves a loopback panel on 127.0.0.1. Keep it local. Treat other software on the same PC as able to access local data. Never expose it with a tunnel or share a diagnostic bundle without review.
- F7 captures the visible game window to recognise candidates. No AI account is needed for that operation. AI replies, auto-questions, detailed analysis and local screenshot retention start off. **When AI images are enabled the initial scope is the game window at native resolution.** It can show names, messages or overlays. Choose no images to keep pixel data local. Text requests can still include information about a match or a player.
- Linked conversations, externally processed text, audio and images follow the selected provider's retention and billing terms. News, icons and optional downloads can make external requests. Windows credentials and the local review folder are separate. Remembered speech grants are stored separately in the Windows vault. Muting, switching to captions or closing the app pauses reuse. Revoke all grants under 语音输出 before sharing this Windows account. Revocation does not delete keys. Delete unwanted keys in the relevant panel and revoke exposed keys with their provider.
- Never send a raw settings folder, login cache, conversation ID, key, personal voice or real match screenshot in a public issue. Use a synthetic example.

**海斗 01** 仅在本机打开副屏，请勿设置公网转发。F7 本机读牌也会截取游戏画面。AI 回答、自动提问、详细分析和本机留图初始关闭。启用 AI 后默认附原分辨率游戏窗口，可能带有昵称、消息和叠加内容。「不发图」仍允许发送文字。绑定对话和云端语音等功能受所选服务的存储与计费规则约束。局外近况、图标和可选下载可能联网。明确确认后可记住普通播报授权，静音和关程序仅暂停播报。换角色后失效。可在「语音输出」撤销授权，保留密钥。泄漏的密钥请到服务商处撤销。请用虚构案例报告问题。

## Workbench · 双语工作台 05

The following guarantees describe the separate workbench. Its optional integrations are documented in the manual.

- It listens on `127.0.0.1` only and rejects requests from other origins. Actions need a token that is created at each start.
- It reads game data from a loopback address only. Riot's root certificate is checked, and the page says so when it does not match.
- Player names are removed when match data arrives.
- It never reads game memory, captures the screen, or sends input.
- It has no accounts, analytics or update checks.

A way around any of these is a security problem. We would like to hear about it.

## 中文

请通过 [GitHub 安全公告](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/security/advisories/new)私下报告，不要先发公开问题。05 双语工作台只在本机监听，只读取本机接口，不读内存、不截屏、不模拟操作，玩家名字读到就丢掉。如果你发现能绕过这些的方法，请告诉我们。
