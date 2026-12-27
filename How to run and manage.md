# How to run and manage AudioCurs

AudioCurs turns PDF, PowerPoint, Word, text files and scans into MP3 lessons.
You use it through one window (it runs the app) and one page (it shows what the app is doing).

App folder on this Mac: `/Users/polijen/Disk_D/Random/audiocurs`


## 1. Every day

**Start**
1. Open the app folder.
2. Double-click `start.command` (Mac) or `start.bat` (Windows).
3. A black window opens, then your page opens in the browser: http://127.0.0.1:8765

**Keep it running**
- Leave the black window open. You can close the browser page and open the address again later.
- The app keeps the computer awake while it runs, even on battery. The screen may turn off.
- Closing the laptop's lid still puts it to sleep, and conversions pause.

**Stop**
- Press Ctrl+C in the black window, or close it.
- If you stop during a conversion: your friend's document starts again next time.
  Your own files have to be dropped on the page again.


## 2. Convert your own files

1. Choose one online and one offline voice (only once; the choice is saved).
2. Turn on "Private" if the text must not go to Microsoft. Then only the offline voice is used.
3. Drop the files on the page.
4. Press Play, or "Open folder" to see the MP3s. They are saved in `output`.


## 3. Your friend

**What your friend needs from you**
- The link: on your page, under "Friend's page", press "Copy link".
- The 8-digit password shown there. Say it on the phone, not in the same message as the link.
- The spoken guide: `ghid/Ghid AudioCurs.mp3`

**What your friend does**
1. Opens the link and types the password. The phone normally remembers it.
2. Chooses one online and one offline voice.
3. Presses "Alege fișiere" and sends documents (at most 35 MB each).
4. Presses "Ascultă" to play the whole course, or "Descarcă tot cursul" to save it.
   Saved files play without internet, with the page closed and with your laptop off.
5. "Arată părțile" opens the list of parts (about 10 minutes each), to play or save just one.
6. "Șterge", at the end of that list, removes the course from the page and moves its files to the Drive trash.
   It asks first. Files that were already downloaded stay.

**Good to know**
- The same link and password work on every device, and all of them show the same documents. A file sent from a laptop can be
  played on the phone.
- Your friend can send files even when your laptop is off. They wait in Google Drive until you start the app.
- For a file over 35 MB, put it by hand in the Drive folder `Random_Uni`, inside `1. De convertit`.
- The page shows the 30 newest documents. Older MP3s stay in Drive, in `2. Audio`.
- If a phone or the link is lost, press "New password" on your page. It logs every phone out.
- The page has no time limit. It stays online, and a phone stays logged in until you make a new password
  (or until more than 10 devices have logged in). An iPhone may forget the login after about a week without opening the page.


## 4. How to know what is happening

**On your page**
- Waiting: the document is in the queue.
- Converting 40%: it is being read or spoken.
- Done: the MP3s are ready.
- Failed: the reason is written next to it.
- Friend's page "Connected" in green: the app is checking Google every 15 seconds.

**In the black window** (normally quiet)
- "Online voice, attempt 1 failed": harmless. The app tries four times, then uses the offline voice.
- "The AI model's text didn't match the page": the app refused text it couldn't confirm. This is the protection working.
- "AudioCurs is already running": it was started twice. Use the page that opens.


## 5. When something is wrong

- **Your friend's page says "Calculatorul este oprit":** start the app, and keep the lid open.
- **"Fișierul nu poate fi deschis acum" from Google:** that is the old link (it starts with script.google.com). It fails on phones
  with several Google accounts. Send the new link, which starts with polijen.github.io.
- **"Linkul nu este complet":** the end of the link was cut off. Copy it again with "Copy link".
- **Some parts have another voice:** Microsoft's service stopped, so the offline voice took over. Convert again later if it matters.
- **The recording says a page could not be read:** ask for a clearer scan.
- **"Old Office format":** open the file and save it as .pptx or .docx.
- **"mise is missing":** run the command written in the black window, then start again.
- **Your page says AudioCurs is not running:** start it again and reload the page.
- **Anything else:** close the black window, start again, and read the last lines in it.


## 6. What happens inside

**When you start the app**
1. `start.command` or `start.bat` checks that Python and the libraries are installed.
2. The app starts, loads the offline voices, connects to Google and opens your page.

**When a document arrives** (the files are in the inner `audiocurs` folder)
1. `server.py` receives your file, or `friend_link.py` collects your friend's file from Google.
2. `pipeline.py` runs the steps below and saves the MP3s.
3. `extract.py` takes out titles, paragraphs and tables. It drops letterheads and page numbers.
4. `scan.py` and `ocr_worker.py` read scanned pages: a fast reader first, the AI model only for difficult pages and tables.
5. `normalize.py` turns abbreviations and numbers into words ("art. 288" becomes "articolul două sute optzeci și opt").
6. `tts.py` speaks the text with the online voice, or the offline one if the online service fails.
7. `friend_link.py` sends each finished part to your friend's page.

**Other code files**
- `__main__.py` starts everything and keeps the computer awake.
- `voices.py` is the list of voices. `jobs.py` is the list of documents. `config.py` saves the settings.
- `web/` is your page. `friend/` is your friend's page and the script that runs at Google.
- `docs/index.html` is the finished friend's page that GitHub shows. It is made from `friend/page.html`, so don't edit it by hand.

**Where your friend's page lives**
- GitHub shows the page: https://polijen.github.io/AudioText/
- The script in your Google account keeps the files and checks the password.
- The private link is the page address, then `#`, then the secret part. GitHub never receives what comes after the `#`.
  Without that part the page shows nothing, so it is fine that the page itself is public.


## 7. The folders

- `output`: finished MP3s. Your friend's are in `output/friend`.
- `data`: your settings and SECRET KEYS.
- `ghid`: the spoken guide for your friend and the picture tutorial (open `tutorial/index.html`).
- `audiocurs`: the code.
- `docs`: your friend's finished page, which GitHub shows.
- `tests`: automatic checks of the code.
- `.venv`: the libraries. It is hidden, and the app rebuilds it if it is missing.
- `mise.toml`, `pyproject.toml`, `uv.lock`: which Python and which libraries to use.


**In Google Drive, inside `Random_Uni`** (don't rename or delete these four folders themselves)
- `1. De convertit`: documents that are waiting. Leave them there; they move on by themselves.
- `2. Audio`: finished MP3s, one folder per course. Your friend's page plays them from here.
- `3. Originale`: the documents that were sent, after converting. You can delete these any time.
- `Mostre de voce`: the voice samples. Leave them.

To clear a course, use "Șterge" on the friend's page: it clears the list and Drive together. If you delete files only in Drive,
the course stays on the page with buttons that no longer work.


## 8. Commands

Open Terminal (Mac) or PowerShell (Windows) and go to the app folder first. On this Mac:

    cd /Users/polijen/Disk_D/Random/audiocurs

Then:

    mise run start      start the app (same as double-clicking)
    mise run test       check that everything works
    mise run page       rebuild your friend's page after changing it
    mise run update     update the libraries, then test them
    mise upgrade        update Python and uv for this app
    mise self-update    update mise itself (Windows: winget upgrade jdx.mise)

Before `mise run update`, make a copy of the file `uv.lock`. If something stops working after the update,
put the old `uv.lock` back and start the app: the old versions are installed again.

**Why there are several Pythons on the Mac:** Apple has its own (leave it alone), Homebrew has its own, and mise keeps
a separate one just for this app. The app's libraries are in `.venv`, so nothing here affects your other projects.


## 9. What to share, and what not

**With your friend:** the link, the password and the spoken guide.

**With nobody:** the `data` folder and the script from Google. Both contain the keys to your friend's page.

**On GitHub:** the code is at https://github.com/Polijen/AudioText and everyone can read it. The file `.gitignore` keeps
`data` and `output` out of it. Never add them, and don't put course files in the app folder.
The repo has to stay public: on GitHub's free plan the page stops working if you make it private.

**If someone else wants the app:** copy the folder without `data`, `output` and `.venv`. They set up their own Google page.

**Privacy**
- Nothing can connect to your laptop from the internet. The app only asks Google for new files.
- Online voices send the text to Microsoft. Your friend's files also pass through your Google Drive.
- Set the Drive folder `Random_Uni` to "Restricted" in Google Drive, so people with an old folder link can't change it.
  Your friend's page keeps working.


## 10. The Windows laptop

Not tested on a real Windows computer yet.

1. Copy the app folder, without `.venv`. Keep `data`, so your friend's link stays the same.
2. In PowerShell run: `winget install jdx.mise`
3. For difficult scans also run: `winget install Ollama.Ollama`
4. Double-click `start.bat`. The first start needs internet, because it downloads Python and the voices.
5. On the page, under "Scanned PDFs", press "Download the model".

If both laptops are on, each of your friend's documents is still converted only once.


## 11. Changing your friend's page

**The page** (after changing `audiocurs/friend/page.html`, `audiocurs/web/common.*` or the voice list). In the app folder:

    mise run page
    git add -A
    git commit -m "Update the page"
    git push

The new version is online after a minute or two.

**The script at Google** (only after changing `audiocurs/friend/Code.template.gs`):

1. Restart the app. On your page, open "Setup steps" and press "Copy script".
2. Go to https://script.google.com and open the project AudioCurs.
3. Click in the code, select everything, paste, and save.
4. Deploy, then Manage deployments, then the pencil, then Version: "New version", then Deploy.

The link and the password stay the same.


## 12. Limits to remember

- Scans can contain small reading mistakes. Check important numbers and names in the original.
- Handwriting is usually refused.
- Pictures, charts and formulas are not described.
- The online voices are a free, unofficial service. They can be slow or stop working.


## 13. Removing everything

1. Delete the app folder. Save the MP3s from `output` first if you want them.
2. Delete the offline voices (about 400 MB): the folder `.cache/supertonic3` in your home folder.
3. Delete the AI model (about 6 GB): `ollama rm qwen3-vl:8b-instruct`
4. On GitHub, delete the repo AudioText. The page disappears with it.
5. At https://script.google.com delete the project AudioCurs. In Google Drive delete `Random_Uni`.
