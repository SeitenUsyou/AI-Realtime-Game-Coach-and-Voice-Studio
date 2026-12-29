# Beginner guide

**A coach in your headset while you play League of Legends, and one thing to practise afterwards.** The first line should play within about five minutes. For every button and cue in detail, see the [full manual](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/blob/main/docs/manual.en.md).

## 1 Download and open

1. You need 64-bit Windows 10 or 11. Download the [Windows starter kit](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest/download/AI-Game-Coach-Windows.zip).
2. Right-click the ZIP and choose **Extract all**. Open the new AI-Game-Coach folder. The files you need start with 00 to 04.
3. Double-click **01**. A black window opens and stays open while you use the coach. Your browser opens the workbench at [http://127.0.0.1:9897/](http://127.0.0.1:9897/), an address on your own computer.
4. Switch the language at the top right if needed.

**If Windows shows a warning**, that is because the program is not code-signed. Check that the file came from the project's release page. Section 6 explains how to verify it. If your antivirus reports a threat, stop and tell us.

## 2 Hear the coach without starting the game

1. "Simulated match" is selected at the top left. The champion, health and score come from an invented match.
2. Open **Audio output**, lower the volume and select your headset. Click **Test chime**. If only the default is visible, check Windows audio settings or use **Choose device** when available. To limit sound to a headset, select it by name and test it first. The page does not need your microphone.
   Choose **Speech** and close the panel. Click **Turn voice on**. For **Bubbles** or **Beeps**, click **Turn alerts on**. **Text only** works immediately. The large text is the cue, with a reason and two options below.
3. **Next scene** jumps to the next situation. There are 15.

![Picture 1. The coach and its buttons on the left, the scoreboard on the right, and what your gold buys, the detailed notes, habit and voice below.](live.en.jpg)

**No sound?** Test the chime, check the volume and make sure the tab is audible. Test and turn playback on again after reconnecting a device or reloading the page. A missing selected output stops playback. Browser speech needs the system default. Use a Windows voice, a character reference or a short alert to pin a device. If no English voice is listed under "Coach voice", press Win + I, open Time & language, then Speech, and add an English voice. Close the black window and open 01 again.

## 3 Connect your own match

1. Click **My LoL match**. The card says "Waiting for a match".
2. Start League of Legends and enter any match. **Try Practice Tool first**, it affects nobody else.
3. A few seconds after loading, the card shows "In game" with your champion.
4. Click **Turn voice on** or **Turn alerts on** and return to the game. If the coach talks too much, set "How often" to "Less".
5. Next time it waits for your match by itself.
6. To see what your gold buys, press **Choose items**, then **Download item prices**, and add a few items in the order you want them. You do this once per champion.
7. For more detail, read the **Detailed notes** below the card. They are never read aloud. Press **Hold this one** if you need more time, or read them after the match at the bottom of the Review page.

**What it reads**: only the match data that Riot's game serves on your own computer. It does not read memory, capture the screen or press keys, and it does not keep any player names.

**It keeps saying "Waiting"?** Make sure the match itself has started. TFT, spectating and replays are not supported. Then open [this address](https://127.0.0.1:2999/liveclientdata/gamestats) in your browser and continue past the certificate notice. If you see text, the game's side works, so please open an issue. If not, restart the game.

## 4 After the match

A few seconds after the game ends, a message offers your review. **Practise next** is the only goal for your next match. The coach reminds you when it starts, then shows whether the number improved. Recent matches are listed at the bottom and stay in this browser.

![Picture 2. The numbers of the match on the left, what to look at and what to practise on the right.](review.en.jpg)

You can also fill in the form by hand. Kill participation is your kills plus assists, divided by the kills of your whole team. If your team has 32 kills and you took part in 24, enter 75.

## 5 Record a line and use your own voice

1. Click **Send to voice studio** on any cue, or type your own line.
2. Choose a voice, then **Render and play**. Switch the take to B, change the speed and render again.
3. Click **Replay** on both and download the better WAV. Refreshing the page removes takes.

![Picture 3. Voice and speed on the right, the line on the left, takes A and B below.](voice.en.jpg)

**Your own character voice** is optional. You need an NVIDIA GPU, about 40 GB of free space and a clean recording of 5 to 10 seconds that you have the right to use.

1. Save the recording as a real WAV file named **A.wav** in the folder voices, then actor.
2. Double-click **02**, read the information and press Y. Wait until it says the installation is complete. This can take long and needs the internet.
3. Double-click **03** and wait until it says IndexTTS is ready. Then open **01** and choose "actor · reference A".
4. From then on, open 03 first and then 01.

**Is there music or echo in your recording?** Open the Voice studio and scroll down to **Prepare a voice**. It cleans audio or video, cuts it into clips and saves one as a character. Use only your own voice, or a voice whose owner agreed.

1. The first time, click **Download and install**. It downloads about 1.9 GB if the character engine is installed, otherwise about 2.3 GB, or about 4.5 GB with an NVIDIA card. If you stop it, the next try continues.
2. Click **Choose audio or video**, or drop a file on the card. MP4, MKV, MP3 and WAV all work. For a long video, enter the times between which the person speaks, for example 1:05 and 2:30.
3. Click **Start**. The page says how much time is left. The graphics card is busy during this, so do not play at the same time.
4. Listen to the clips, cleaned and original. **Choose one with a single speaker, clear words, no noise and the tone you want.** 5 to 10 seconds works best.
5. Click **Pick**, type a name such as luna, keep "Reference A" and click **Save to the character**. The file goes to the right folder with the right name.
6. For more moods, pick another clip and save it as a mood clip under the same name.

![Picture 4. Choose a file, compare before and after, and save one clip as a character.](prep.en.jpg)

Songs with lyrics count as voices and stay, and two people talking at once cannot be separated. If a clip sounds dull or parts of words are missing, use a quieter part, or untick "Remove echo". If your recording is clean already, untick both boxes and the tool only cuts it.

Read the [model license](https://huggingface.co/IndexTeam/IndexTTS-2.5/blob/main/LICENSE) before you install it.

**Local AI** is optional too. Install [Ollama for Windows](https://ollama.com/download/windows), then use **04** instead of 01. It offers to download a small model of about 1.9 GB.

## 6 If something does not work

**The window of 01 closes at once**: open it from the extracted folder, not from inside the ZIP or from a copy on the desktop.

**The page does not open**: go to [the workbench](http://127.0.0.1:9897/) yourself. If an old black window is still open, close it and try again.

**02 stops half way**: check free space and the internet connection, then run 02 again. Finished downloads are reused. If a path is too long, extract the kit to a shorter folder such as D:\Coach.

**"Prepare a voice" does not finish installing**: check the internet connection, make sure about 12 GB are free and click "Download and install" again. To start over, close 01 and delete the folder prep inside runtime.

**"Prepare a voice" is very slow**: if the page says that the processor does the work, no usable NVIDIA card was found. It will finish, but choose a short part. If you do have such a card, update its driver, delete the folder prep inside runtime and install again.

**03 reports out of memory**: close large games and other models, then try a short line.

**Check the download**: get SHA256SUMS.txt from the same release page. In PowerShell type Get-FileHash, a space, drag the ZIP into the window and press Enter. Compare the result with the line for the ZIP.

**Remove everything**: delete the folder. Press "Clear" under Recent matches first to remove the history from your browser.

**Still stuck?** [Open an issue](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/issues) with the number you clicked, where it stopped and the last line you saw. Please hide names, accounts and local paths in screenshots.
