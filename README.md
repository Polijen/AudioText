# AudioCurs

Turns PDF, PowerPoint, Word and text files into MP3 lessons, in Romanian, English or Russian. Everything it uses is free.

- **Your page** (`http://127.0.0.1:8765`) converts files on this computer straight away.
- **Your friend's page** is always online, even when this computer is off. Files wait in Google Drive until the computer is on.

For everyday use, read [How to run and manage](How%20to%20run%20and%20manage.md).

## Start

| | First time only | Every time |
|---|---|---|
| **Mac** | `curl https://mise.run \| sh` (already done on this Mac) | double-click `start.command` |
| **Windows** | `winget install jdx.mise`, then open a new window | double-click `start.bat` |

The first start downloads Python, the libraries and the offline voices (about 400 MB), so it needs internet. After that the
offline voices work without internet.

Keep the window open while files are converting. The app keeps the computer awake for as long as it runs, even on battery; the screen
may turn off, but closing the lid still puts the computer to sleep. To stop the app, press Ctrl+C in the window or close it.
If you stop it during a conversion, your friend's document starts again next time. Your own files have to be added again.

MP3s are saved in `output`, and your friend's in `output/friend`.

## Moving to the other computer

Copy this folder **without `.venv`**, then start it there. The `data` folder holds the keys to your friend's page, so both
computers work with the same page. If both are on, each file is converted only once. Don't share the `data` folder.

## Friend's page

The page itself is `docs/index.html`, shown by GitHub Pages at <https://polijen.github.io/AudioText/>. It holds no keys. It talks to a
script in your own Google account, which checks the password and uses one Drive folder. Follow "Setup steps" on your page once.

- `1. De convertit`: files that are waiting. You can also drop files here by hand.
- `2. Audio`: finished MP3s.
- `3. Originale`: documents that are finished.

Finished lessons can be played on the page or saved: the whole course as one MP3 (two hours at most per file, and a separate file
for each voice), or one part from the list under "Arată părțile". "Șterge" moves a course's files to the Drive trash.

Your page shows the private link and an 8-digit password. The phone remembers the password. Ten wrong guesses block logging in for
15 minutes. If the link or a phone is lost, press "New password": it logs every phone out.

The private link is the page's address followed by `#`, the script's id and the friend's key. Browsers don't send the part after `#` to
GitHub. The page asks Google without cookies, because Google refuses pages opened in a browser with several Google accounts.

Nothing can connect to your computer from the internet. The app only asks the script at Google for new files.
The Drive folder itself can be set to "Restricted" in Google Drive; the page keeps working, because the script runs as you.

After changing `friend/page.html`, `web/common.*` or the voices, run `mise run page`, commit and push.
After changing `friend/Code.template.gs`, copy the script again, paste it over the old one, then choose
Deploy → Manage deployments → Edit → New version. The link stays the same.

## Scanned PDFs

Pages without text are read in two steps:

1. **Fast reader** (Tesseract, included): a few seconds a page, no graphics card needed.
2. **AI model** (Qwen3-VL in Ollama, on this computer): only for pages the fast reader can't read well, or that contain a table. It takes
   one to two minutes a page on the Mac. The switch is under "Scanned PDFs" on your page.

To use the AI model, install [Ollama](https://ollama.com) (Windows: `winget install Ollama.Ollama`), restart AudioCurs and press
"Download the model". The app picks the largest model that fits: the 8B with about 7.5 GB of graphics memory or more, otherwise the 4B.

A language model can invent believable text on an unreadable page. So its text is used only when the fast reader confirms it;
other pages and passages are left out, and the recording says so. Handwriting is usually refused for this reason. The recording also
says that the document is a scan and may contain mistakes.

## Python, mise and updates

`mise` installs tools per project. `mise.toml` says which Python this project uses, `uv` installs the libraries into `.venv`,
and `uv.lock` records their exact versions, so both computers run the same thing.

| Update | Command (in this folder) |
|---|---|
| the libraries, then test them | `mise run update` |
| Python and uv | `mise upgrade` |
| mise itself | `mise self-update` (Windows: `winget upgrade jdx.mise`) |

`mise run test` runs the tests. The friend-page tests also need Node.js and are skipped without it.

## How the code works

A document passes through these files, in this order:

| Step | File in `audiocurs/` | What it does |
|---|---|---|
| Start | `__main__.py` | Starts the app, keeps the computer awake, opens the browser |
| Your page | `server.py`, `web/` | Shows the page and receives the files you drop on it |
| Friend's files | `friend_link.py` | Asks Google for new files every 15 seconds, and sends the MP3s back |
| Whole conversion | `pipeline.py` | Runs the steps below, splits the text into parts, saves the MP3s |
| Reading | `extract.py` | Takes titles, paragraphs and tables out of PDF, PowerPoint, Word and text files |
| Scans | `scan.py`, `ocr_worker.py` | Fast reader first, AI model for difficult pages, and the check against invented text |
| Speech text | `normalize.py` | Turns abbreviations, numbers and symbols into words |
| Voices | `tts.py`, `voices.py` | The online and offline voices, and the switch between them |
| Lists and settings | `jobs.py`, `config.py` | What is being converted, and `data/settings.json` |

`friend/` holds your friend's page (`page.html`, built into `docs/index.html`) and the script that runs at Google (`Code.template.gs`). `tests/` checks all of this.

## What to share

- Your friend gets the link, the password (separately) and `ghid/Ghid AudioCurs.mp3`.
- Never share the `data` folder or the script you paste into Google: both contain the keys to your friend's page.
- To give the app to someone else, copy the folder without `data`, `output` and `.venv`. They then set up their own Google page.

## Limits

- Scans can contain reading mistakes, and small ones aren't announced. Check important numbers and names in the original.
- Pictures, charts and formulas aren't described.
- The online voices are a free, unofficial Microsoft service. They can be slow or stop working; the app then uses the offline voice.
- Online voices send the document's text to Microsoft. Mark a document as private to keep its speech on this computer. The friend's
  files still pass through your Google Drive.
