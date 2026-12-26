# Full manual

[中文](manual.md) · [Beginner guide](start.en.md) · [For developers](connect.en.md) · [Home](../README.md)

Everything the program does: each page, each button, when each cue appears, where data goes and what is not possible yet. If you only want to get going, the [beginner guide](start.en.md) is enough.

- [1. What this program is for](#1-what-this-program-is-for)
- [2. How it fits together](#2-how-it-fits-together)
- [3. The Live page](#3-the-live-page)
- [4. When the coach speaks](#4-when-the-coach-speaks)
- [5. One habit at a time](#5-one-habit-at-a-time)
- [6. The Review page](#6-the-review-page)
- [7. The Voice studio](#7-the-voice-studio)
- [8. Using your own character voice](#8-using-your-own-character-voice)
- [9. Local AI](#9-local-ai)
- [10. Language, keys and personal artwork](#10-language-keys-and-personal-artwork)
- [11. Files and options](#11-files-and-options)
- [12. Where data goes](#12-where-data-goes)
- [13. Riot's rules and account safety](#13-riots-rules-and-account-safety)
- [14. What it cannot do yet](#14-what-it-cannot-do-yet)
- [15. Questions and answers](#15-questions-and-answers)

## 1. What this program is for

A League of Legends practice partner that runs on your own computer and opens in your browser. It does three things:

1. **During a match** it says one short sentence at key moments, such as "They are 2 players down. This is a window."
2. **After a match** it picks the one thing most worth practising from your numbers and writes a review.
3. **When the next match starts** it reminds you, then shows whether that number improved.

You choose the voice. Installed Windows voices in English or Chinese work out of the box. An optional voice engine can speak as your own character, from recordings you have the right to use.

**No language model is needed.** Live cues and reviews come from written rules, so they are fast and predictable, and section 4 explains every one of them. You can add a local model through Ollama, see section 9.

It suits newer players, people who lose track in team fights, and anyone who wants to fix one bad habit on purpose. It never decides for you and never plays for you.

## 2. How it fits together

```mermaid
flowchart LR
  A[League match] -- official local API<br>once a second --> B[All player names removed]
  B --> C[Read the situation]
  C -- when it matters --> D[Voice + explanation]
  C -- match ends --> E[Automatic review]
  E --> F[One habit to practise]
  F -- reminder next match --> C
  D -. keep this line .-> G[Voice studio<br>WAV file]
  E -. spoken line .-> G
```

The simulated match takes the same path. Only the game is replaced, by a scripted 25-minute match with invented champions. What you hear in the demo is what you would hear in a real game.

## 3. The Live page

**Source switch at the top**

| Option | Meaning |
| --- | --- |
| Simulated match | Works without the game. 15 scenes, 8 seconds each, in a loop |
| My LoL match | Reads the match you are playing. Your choice is remembered |
| Custom feed | Appears with `--feed`, for developers. See [For developers](connect.en.md) |

**The large card**

- **Large text** is what the coach says now. **The line below** gives the reason and two options. A cue stays for about 26 seconds, then the quiet line returns.
- The coloured edge shows the tone. Orange is danger, yellow is a chance or praise, green is normal.
- **The scoreboard** shows your champion, level, health, KDA, kill participation, gold, minions and how many players are alive on each side.
- **Turn voice on / off** controls speech. It is off by default.
- **Send to voice studio** takes the line to the voice page so you can record it.
- **Pause demo / Next scene** appear only in the simulated match.
- **Ask local AI** appears only when Ollama is connected.

**Below the card**

- **Coach log**: the last 6 cues with match time. Each can go to the voice studio.
- **One habit this game**: the current goal. Change it or switch it off. The small numbers are your recent matches.
- **Coach voice**: choose who speaks.
- **How often**: "Less" doubles every waiting time, "More" halves it.
- **More settings**: key bindings.

**Connecting a real match**: choose "My LoL match" and start a game as usual. A few seconds after loading, the card shows "In game". The order does not matter. If the coach joins late it does not guess what happened earlier, and the review leaves out two statistics.

**One screen is enough**: turn the voice on and leave the page in the background. A background thread reads the match, so nothing is lost while the page is hidden. If the voice stops, the browser has probably put the tab to sleep: add `127.0.0.1` to the exceptions in its memory-saver settings. A second screen makes the explanations easier to read.

## 4. When the coach speaks

This table is generated from the code, so it always matches the real behaviour. The numbers are examples.

<!-- cues -->
| Situation | What you hear | Priority | Repeats after |
| --- | --- | --- | --- |
| First 90 seconds, no habit set | **Coach ready. Look at their team: who is hardest to deal with?**<br>Pick one enemy to stay away from, or pick one ally to follow into fights. | Medium | each time |
| First 90 seconds, habit set | **One habit this game. Spend your gold before you reach 3000.**<br>Doing it once already counts, and I will compare afterwards. Or switch to another goal any time. | Medium | each time |
| Health falls to 30% or less. Rearmed above 42% | **24% health left. Know your way out.**<br>Fall back towards an ally or a tower, or wait until your key ability is ready again. | High | 45 s |
| You die, and neither case below applies | **Take a breath. Where did that start to go wrong?**<br>Maybe you stood too far forward, or maybe you went in before your team. Pick one to change. | Medium | each time |
| You die holding 3000 gold or more | **You died holding 3180 gold. See what you can afford now.**<br>Finish a full item, or buy the small piece that keeps you alive a little longer. | Medium | each time |
| You die within 25 seconds of respawning | **Down again 12 seconds after respawning. Wait for the team?**<br>Group up first, or take a route further away from the enemy. | Medium | each time |
| You respawn | **Back up. Check where your team is.**<br>Join the larger group, or collect a safe wave nearby first. | Low | 60 s |
| They have at least 2 more players dead, and you are alive | **They are 2 players down. This is a window.**<br>Push a tower or take vision, or reset for items. Tab shows how long they stay dead. | Medium | 60 s |
| Same, on the Howling Abyss | **They are 2 players down. This is a window.**<br>Push forward together, or clear the wave and pick up health. Tab shows how long they stay dead. | Medium | 60 s |
| Your team has at least 2 more players dead, and you are alive | **We are 2 players down. No rush to fight.**<br>Clear the wave under a tower, or keep your distance until your team is back. | High | 60 s |
| You get a double kill or better | **Nice, 2 kills in a row! Check who is still around.**<br>Keep the pressure if you are healthy, or leave now and keep what you earned. | Medium | 20 s |
| Level 6 / 11 / 16 with an unspent point and the ultimate not ranked | **Level 6: your ultimate can be ranked up.**<br>Use it to catch someone alone, or keep it to protect yourself and your team. | Medium | each time |
| A skill point unspent for 8 seconds, outside a fight | **Unspent skill points: 2.**<br>Rank your main damage ability, or the one that helps you move or survive. | Low | 45 s |
| Alive and carrying 3000 gold or more | **You are carrying 3180 gold.**<br>Look for a chance to recall and spend it, or push this wave first and then go. | Medium | 240 s |
| Same, on the Howling Abyss (the shop opens only while dead) | **You are carrying 3180 gold.**<br>This mode only sells while you are dead. Plan the item now, or look for a trade that is worth it. | Medium | 240 s |
| Your team takes a dragon, Elder Dragon, Baron or Herald | **We took the dragon.**<br>Group up and push a lane with it, or restock vision and items first. | Medium | each time |
| They take one of these | **They took the dragon.**<br>Clear waves and hold the towers, or trade for something on the other side. | Medium | each time |
| Their inhibitor falls | **Their inhibitor is down.**<br>Advance together with the super minions, or set up the next dragon or baron. | Medium | 60 s |
| Your inhibitor falls | **We lost an inhibitor.**<br>Leave one player on the super minions, or stay grouped and look for one good fight. | Medium | 60 s |
| Summoner's Rift at minute 10 and 20, except jungle and support | **68 minions at 10 minutes, 6.8 per minute.**<br>Compare with your own last game. Were they lost under tower, or while you were roaming? | Low | each time |
| Nothing else to say. Shown, never spoken | **It is quiet. Take a look at the minimap.**<br>Tidy up your items, or agree on the next target with your team. | Silent | each time |
| The match ends | **Game over, good work. Your review is ready.**<br>See what to practise next, or get some water first. | Medium | each time |
<!-- /cues -->

**When several things happen at once**

- The higher priority wins.
- During a fight only high-priority cues are spoken, plus praise for multikills. Losing 12% health within 4 seconds, or taking part in a kill, counts as a fight for 5 seconds.
- There is always a gap between two cues: 4 seconds for high, 10 for medium, 22 for low. Death and end-of-match cues do not wait.
- A cue that missed its moment is dropped, never replayed late.
- A new cue replaces one that is still being spoken.

**What it uses**: match time, your level, health, gold, ability ranks, KDA and minions, who is dead on both teams, and objective events. You can see all of this on your screen or by pressing Tab.

**What it does not know**: positions, vision, cooldowns, minion waves or voice chat. It will not say where the enemy jungler is, and it cannot tell whether a fight is winnable.

## 5. One habit at a time

Trying to fix five habits at once usually fixes none. Each match has one goal, and each goal has a number that can be compared.

| Goal | Number | Chosen when |
| --- | --- | --- |
| After respawning, count your allies before going in | Deaths within 25 seconds of respawning | It happened at least once |
| Spend your gold before you reach 3000 | Deaths holding 3000 gold or more | None of the above, and it happened at least once |
| Find your way out before a fight starts | Deaths | 6 or more deaths, and over 0.25 per minute. On the Howling Abyss 0.6 |
| Check your team and the next target before you leave the group | Kill participation | Below 50% |
| Choose the ally you will follow before the fight | Kill participation | None of the above |

The list is checked from top to bottom and the first match is used. It updates after every game. You can pick another goal on the Live page or choose "No goal".

The next match starts with this reminder. Afterwards the review shows the comparison, for example "Deaths with 3000+ gold: 2 → 0. That is progress."

## 6. The Review page

**With a connected match** the form fills in by itself a few seconds after the game ends. Sessions under 3 minutes are ignored. If the game closed before the result could be read, it says "Unknown" and you can correct it.

**Without one** fill in the form and press "Write review".

| Field | How to fill it in |
| --- | --- |
| Champion | Anything, up to 24 characters |
| Result | Win, loss or unknown |
| Kills / deaths / assists | Separated by slashes, for example `8/4/16` |
| Kill participation | (your kills + assists) ÷ team kills × 100, as a whole number |
| Deaths holding 3000+ gold | Optional. Counted automatically in a connected match |
| Deaths within 25 s of respawning | Optional. Counted automatically in a connected match |

**The four parts of the notes**

- **What stood out**: one point backed by a number.
- **Worth a second look**: which moment to rewatch, and with what question.
- **Practise next**: the goal for the next match.
- **Spoken line**: a sentence made for reading aloud. You can send it to the voice studio.

**Buttons**

- **Practise this next** sets the goal, also for numbers you typed in.
- **Save review** downloads `match-review.json`. "Import" reads it back.
- **Local AI review** appears only when Ollama is connected.
- **Recent matches** shows 12 and keeps up to 50. Click a row to open it again. "Export all" and "Clear" are next to the title.

## 7. The Voice studio

Record one line two ways, listen, keep the better one. Up to 600 characters in English or Chinese.

**Three kinds of voice**

| Voice | Adjustable | WAV export | Needs |
| --- | --- | --- | --- |
| Windows voices | Speed | Yes | Windows 10 / 11 with a voice for that language |
| Character references | Speed, mood, emotion strength, seed | Yes | NVIDIA GPU and the optional engine, section 8 |
| Browser voices | Speed | No, preview only | Nothing |

**Controls**

- **Mood**: auto, as recorded, calm, gentle, sweet, playful, happy, excited, confident, teasing, urgent, angry or sad. Only character references use it.
- A tag at the start of a line, such as `[gentle]` or `[urgent]`, sets the mood and is not read aloud.
- **Speed**: 0.80 to 1.25.
- **Emotion strength**: 20% to 100%.
- **Seed**: the same number makes similar takes easier to repeat. Leave it empty for a random one.
- **Take A / B** decides where the next recording goes. The other one is kept.
- **Show reading** previews how Chinese text will be read, including scores, percentages and characters with several readings. The line itself does not change.
- **Load settings** restores the voice and speed of a finished take.
- Shortcuts: `Ctrl + Enter` renders, `Esc` stops.

Takes live in the open page. **Refreshing removes them**, so download the ones you like.

## 8. Using your own character voice

Optional, using [IndexTTS 2.5](https://github.com/index-tts/index-tts). It needs Windows x64, an NVIDIA GPU, about 40 GB of space and an internet connection for the first install. The [beginner guide](start.en.md) has the steps.

**Use only your own voice, or one whose owner clearly agreed.** The project ships no character voices.

```text
voices/
  luna/            character name: lower-case letters, digits, - or _
    A.wav          reference, up to three: A, B, C
    B.wav
emo_clips/
  luna/
    gentle.wav     optional clip for a gentle tone
    urgent.wav
    happy.wav
    happy_2.wav    several clips per mood are fine
```

Clip names: `calm`, `gentle`, `sweet`, `playful`, `happy`, `excited`, `proud`, `tease`, `urgent`, `angry`, `sad`.

If a mood is missing, a similar mood of the same character is used, then the reference as recorded. The take shows which one was used. Clips of other characters are never borrowed.

## 9. Local AI

Optional. Install [Ollama](https://ollama.com), download a model, then start with launcher 04 or `python run.py --model NAME`.

- **Ask local AI** sends only match time, level, health, gold, KDA, whether you are dead, how many players are alive and the mode.
- **Local AI review** sends only the numbers in the review form.
- If the match has changed a lot by the time the answer arrives, the answer is dropped.
- Requests go to port 11434 on this computer. If you pick a cloud model in Ollama, Ollama decides what goes online.
- Models make mistakes. The built-in rules always work, and the page shows where a text came from.

## 10. Language, keys and personal artwork

- **Language**: switch between English and Chinese at the top right. Interface, cues, reviews and the Windows voice change together. The first start follows your browser.
- **Keys**: under "More settings". They only affect keys mentioned by the local AI or a custom feed. Game settings are never touched.
- **Personal artwork**: create a `theme` folder next to launcher 01 and add `banner.jpg`, `banner.png` or `banner.webp`. It appears above the coach card after a restart and stays on your computer. Use pictures you have the right to use.

## 11. Files and options

**Inside the Windows starter kit**

| File | Purpose |
| --- | --- |
| `00-English-guide.html` | Offline guide with pictures. The Chinese one is next to it |
| `01-打开工作台.cmd` | Open the workbench. Use this one normally |
| `02-安装角色引擎.cmd` | Optional: install the character voice engine once |
| `03-启动角色引擎.cmd` | Start that engine, then open 01 |
| `04-本地AI工作台.cmd` | Optional: use instead of 01 for local AI |
| `voices`, `emo_clips`, `theme` | Your own voices and artwork |

**From source**: Python 3.10 or newer, no packages to install. Run `python run.py`.

| Option | Purpose |
| --- | --- |
| `--port 9900` | Another port. The default is 9897 |
| `--no-browser` | Do not open a browser |
| `--assets FOLDER` | Where `voices`, `emo_clips` and `theme` are. Default: current folder |
| `--model NAME` | Use a local Ollama model |
| `--feed frame.json` | Use your own data file |
| `--simulate 2998` | Serve a fake League API for development |
| `--lol-url http://127.0.0.1:2998` | Read the match from this local address |
| `--install-voice`, `--start-voice` | Install or start IndexTTS |

## 12. Where data goes

| Data | Where it is kept | Does it leave the computer |
| --- | --- | --- |
| Screen, chat, key presses | Never read | No |
| Names of all players | In memory, only to tell the teams apart, then dropped | No |
| Your level, health, KDA and so on | In memory. One summary remains after the match | No |
| Up to 50 summaries, goal, settings | Your browser | Only if you export them |
| Recordings | The open page | Only if you download them |
| Reference voices | Your own folder | No |

The workbench accepts connections from this computer only. There are no accounts, no analytics and no update checks. It goes online only when you install the voice engine or download a model.

## 13. Riot's rules and account safety

The program sends read requests to `https://127.0.0.1:2999` and nothing else. That is the [Live Client Data API](https://developer.riotgames.com/docs/lol) which League of Legends serves while a match is running.

**It never** reads memory, captures the screen, injects code, sends input, changes game files or reads client login data.

**Left out on purpose, following [Riot's policy](https://developer.riotgames.com/docs/lol)**: enemy ultimate and Flash timers, augment win rates, skill ratings and identifying hidden players. Every cue gives two options and leaves the choice to you.

No third-party tool can promise that it will never lead to a penalty, so please judge for yourself. This project is not endorsed by Riot Games.

## 14. What it cannot do yet

- League of Legends on Windows only. The source runs elsewhere but has not been tried with real matches there.
- TFT, spectating and replays are not supported.
- It does not know positions, so it gives no advice on movement or paths.
- It does not know individual champions. Cues are the same for all of them.
- Skill-point reminders are off for Aphelios, Elise, Jayce, Nidalee, Karma, Udyr and Hwei, whose ranks work differently.
- It reads once a second, so very short moments can be missed.
- The program is not code-signed, so Windows may show a warning.

## 15. Questions and answers

**It keeps saying "Waiting"**: make sure you are in the match, not in champion select. Then open `https://127.0.0.1:2999/liveclientdata/gamestats` in a browser and continue past the certificate notice. If you see text, the game's side works, so please open an issue. If not, restart the game.

**"The game's local certificate was not recognised"**: data still comes from this computer only and you can continue. Please tell us your game version.

**No sound**: check that the voice is turned on, then try a line in the voice studio. If a language is missing, install a Windows voice for it.

**Too chatty or too quiet**: change "How often".

**Does it cost frames?** Reading the match is light, once a second. The character voice engine uses the GPU, so choose a Windows voice if you want every frame.

**Does it work in ARAM?** Yes. Cues about shopping and pushing are worded for the Howling Abyss, and the limit for deaths is wider.

**How do I remove it?** Delete the folder. Press "Clear" first to remove the match history in your browser.

Anything else: [open an issue](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/issues) in English or Chinese. Please do not upload recordings, keys or other people's names.
