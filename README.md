# Day Read

A daily reading page for an e-ink reader (built for the Onyx Boox C69HD: 758x1024, 16 greys, no front light).
Every morning at 5:30 AM IST, GitHub Actions builds one page and publishes it to GitHub Pages.
You open one bookmark on the Boox and it is always today's edition (about 15-20 minutes of reading).

No AI, no server, no paid service.

## What is in each edition

| Section | Sources |
|---|---|
| Today at a glance | Weather (Open-Meteo, Dehradun) and top headlines |
| India & Uttarakhand | Google News (Uttarakhand / Dehradun), The Hindu, Indian Express |
| World | BBC World, Wikipedia "In the news" |
| Tech | Hacker News, MIT Technology Review, Ars Technica, The Verge (one full article pulled in) |
| Curious corner | Fun fact, invention of the day and "on this day" (Wikipedia), featured article, research paper (Hugging Face Daily Papers, arXiv fallback), Quanta |
| Rabbit holes | r/etymology, r/slatestarcodex, r/SideProject, r/InternetIsBeautiful, r/HighStrangeness |
| Creative | Art from The Met (public domain), NASA picture of the day, a writing prompt |
| Play | Wordle-style daily word game (`game.html`) |

It also writes `dayread.epub`, the same edition for offline reading.
Images are converted to contrast-boosted grayscale, 700px wide.

## Setup (about 10 minutes)

1. **Create the repo.** On GitHub: New repository, name it `dayread`, set it to **Public** (simplest for free Pages). Do not add a README.
2. **Upload these files.** Either drag the whole folder into the web page ("uploading an existing file"), or from a terminal:
   ```bash
   cd dayread
   git init -b main
   git add .
   git commit -m "Day Read"
   git remote add origin https://github.com/YOUR_NAME/dayread.git
   git push -u origin main
   ```
   Make sure the hidden folder `.github/workflows/` is included.
3. **Turn on Pages.** Repo, Settings, Pages, Build and deployment, Source: **GitHub Actions**.
4. **Run it once.** Repo, Actions tab, "Build Day Read", **Run workflow**. Wait 2-3 minutes for a green tick.
5. **Open your link:** `https://YOUR_NAME.github.io/dayread/`
6. **On the Boox:** open that link in NeoBrowser, bookmark it, and add it to the home screen if you like.
   In the Boox app optimisation settings for the browser, pick a "Text" or "Fast" refresh mode to cut ghosting.

From then on it rebuilds itself every day. You do nothing.

### Optional: your own NASA key
The picture of the day works with NASA's shared `DEMO_KEY`, which can be rate-limited.
Get a free key at api.nasa.gov, then Settings, Secrets and variables, Actions, New secret, name `NASA_API_KEY`.

## Test it on your own computer

```bash
pip install -r requirements.txt
python build.py
python -m http.server -d site 8000     # then open http://localhost:8000
```

## Customising (everything is at the top of `build.py`)

- `LOCATION`: weather city.
- `FEEDS`: add or remove news feeds. Each entry is `(url, source name, how many items)`.
- `SUBREDDITS`: add or remove subreddits.
- `FULLTEXT_FROM`: which feeds get one full article pulled into "Read the full piece".
- `PROMPTS`: your own writing prompts.
- `words.json`: the answer list for the word game.
- The schedule is in `.github/workflows/daily.yml`. GitHub uses UTC, so `0 0 * * *` is 5:30 AM IST.

## Things to know

- **Reddit may block GitHub's servers** on some days. That section then shows empty and the footer says "Not available today". Nothing else breaks. If it happens a lot, remove Reddit from `SUBREDDITS` or tell me and we swap it for a similar source.
- **Any source can fail** (site down, feed changed). The build skips it and lists it in the footer.
- **Scheduled runs can start 5-30 minutes late.** If you read at 6 AM, schedule it earlier.
- **The 60-day rule:** GitHub pauses scheduled workflows in repos with no activity for 60 days. The workflow commits a tiny `.last-run` file each scheduled run to prevent that.
- **Full articles** come from clean text extraction. Some sites (paywalls, heavy JavaScript) will not extract; those items just show the summary and link.
- **The word game** is a no-animation, black-and-white Wordle-style puzzle with on-screen and physical-keyboard controls. It accepts any five letters as a guess (no dictionary check), follows the edition's India date, and saves progress in the browser. If your Boox browser clears site data, progress resets.
- **Reddit and Hacker News content is user-written and unverified.** The Strange corner is labelled for that reason.
- This build was tested here with simulated responses, because the build environment could not reach the real sites. Your first real run on GitHub is the true test; check the footer for any source that failed and tell me.

## Ideas for later

Chess puzzle of the day (Lichess API), "guess the year" quiz from On This Day, a saved-links list, more Indian regional feeds, a second edition at evening.
