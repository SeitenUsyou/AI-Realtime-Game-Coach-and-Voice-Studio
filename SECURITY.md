# Security · 安全

**Supported version:** the latest release.

**Report a problem privately** through [GitHub security advisories](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/security/advisories/new). Please do not open a public issue for something that could harm users. This is a small project, so expect an answer within about a week.

## What the program is designed to guarantee

- It listens on `127.0.0.1` only and rejects requests from other origins. Actions need a token that is created at each start.
- It reads game data from a loopback address only. Riot's root certificate is checked, and the page says so when it does not match.
- Player names are removed when match data arrives.
- It never reads game memory, captures the screen, or sends input.
- It has no accounts, analytics or update checks.

A way around any of these is a security problem. We would like to hear about it.

## 中文

请通过 [GitHub 安全公告](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/security/advisories/new)私下报告，不要先发公开问题。程序只在本机监听，只读取本机接口，不读内存、不截屏、不模拟操作，玩家名字读到就丢掉。如果你发现能绕过这些的方法，请告诉我们。
