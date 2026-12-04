# Setup guide (for beginners)

This takes about 20 minutes, once. After that everything runs by itself.

## 1. Get the two free keys

**Gemini (the AI checker)**
1. Go to <https://aistudio.google.com> and sign in with your Gmail.
2. Click **Get API key** → **Create API key**. Copy the key (it starts with `AIza`).

**Tavily (web search)**
1. Go to <https://app.tavily.com> and sign up. "Continue with Google" works. Choose the free plan (1,000 searches/month, no card).
2. Copy the API key from the dashboard (it starts with `tvly-`).

> Never paste keys into code, chats, issues or emails. They only go into GitHub "Secrets" (next step).

## 2. Put the keys into the repository as secrets

Repository → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**

| Name | Value |
|---|---|
| `GEMINI_API_KEY` | your Gemini key |
| `TAVILY_API_KEY` | your Tavily key |

## 3. Let the robot save its results

Repository → **Settings** → **Actions** → **General** → **Workflow permissions** → choose **Read and write permissions** → **Save**.

## 4. Turn on the website

Repository → **Settings** → **Pages** → **Build and deployment**:
- Source: **Deploy from a branch**
- Branch: **main**, folder **/ (root)** → **Save**

After a minute or two, the page shows your site address, for example `https://YOUR-NAME.github.io/grad-assistantships-usa/`.

## 5. Tell the website its repository name

Open `assets/app.js` and change the first setting line:

```js
const REPO = "YOUR-NAME/grad-assistantships-usa";
```

This makes the "Submit a position" and "Report a problem" links work.

## 6. Create two labels (for submissions and reports)

Repository → **Issues** → **Labels** → **New label**: create `submission`, `listing-problem` and `paste`.

## 7. Run it for the first time

Repository → **Actions** → **Daily update** → **Run workflow** → **Run workflow**.

- The first run checks many pages, so it can take 30–60 minutes.
- When it finishes with a green tick, open `data/report.json` to see which sources worked.
- Refresh your website.

After this, it runs by itself every morning.

---

## Everyday tasks

**Add a posting by hand.** Paste its URL on a new line in `data/add_urls.txt` and commit. Or use the "Submit a position" link on the website.

**Add a LinkedIn post (or any posting the robot cannot open).** Open
`https://github.com/Nishani53/grad-assistantships-usa/issues/new?template=paste-posting.yml`
(bookmark it, or add it to your phone's home screen; the GitHub app works too). Give any of:
- the **text** of the post (tap "…see more" first),
- a **screenshot** or the flyer picture (attach it in the second box),
- the **link** to the post.

Press **Create**. About two minutes later the robot replies on the issue with "✅ Added …" and a link to the new
page, then closes the issue. If it replies "❌ Not added", it says why; add more text or a clearer screenshot with
**Edit**, then **Reopen**, and it tries again.

What it costs: **one Gemini request per posting, no Tavily searches**, at most 10 postings a day
(`PASTE_AI_PER_DAY` in `pipeline/config.py`); more wait until the next morning. If Gemini's daily limit is already
used up, the posting is still added with free text recognition and keyword rules (a simpler listing), and Gemini
rewrites it properly on a later run. LinkedIn itself is never opened (it blocks robots), but `lnkd.in/...` links
inside the post are followed to the university's own page. The daily robot never re-checks pasted listings; they
leave the site after their deadline (or after 4 months if there is none), like every other listing.

Only you (the repository owner) can use the form; anyone else gets a polite reply pointing to "Submit a position".
To let a helper paste too: Settings → Secrets and variables → Actions → **Variables** → New variable
`PASTE_USERS` = their GitHub username(s), separated by commas.

To try it on your computer without publishing anything:
`python -m pipeline.paste --text-file post.txt --image flyer.png --dry-run` (add `--no-ai` to see the free fallback).

**Add a job board.** Copy an existing line in `BOARDS` inside `pipeline/config.py` and change the name and URL. Use:
- `kind="page"` for a single page that lists positions (most lab or department pages)
- `kind="links"` with a `link_pattern` for a board where each posting has its own page
- `kind="rss"` for an RSS feed

**Search more topics.** Add words to `SEARCH_TOPICS` in `pipeline/config.py`.

**Read a run's log.** Actions → click a run → **update** → expand **Collect, check and publish positions**. Look for these lines:
- `[BOARD] name: N candidates` or `FAILED` – one line per job board
- `[SEARCH]` – web search results
- `[AI] Daily quota reached` – normal on busy days; the rest wait until tomorrow
- `[RESULT]` – the final count
- `[PASTE]` – pasted postings (run **Paste a posting**, or the first steps of the daily run for any that waited)

## Troubleshooting

| Problem | Fix |
|---|---|
| Run fails at "Save updated data" with a permission error | Do step 3 |
| `[SEARCH] TAVILY_API_KEY not set` or checker = rules | A secret is missing or misspelled (step 2) |
| `Tavily rejected the key` | Copy the key again from app.tavily.com |
| Gemini errors mentioning the model | Add a repository **variable** (not a secret) named `GEMINI_MODEL` with a model name from AI Studio, e.g. a "flash-lite" model |
| A board shows `FAILED` every day | Its website changed or blocks robots. Fix its URL in `config.py` or remove it |
| The daily runs stopped | GitHub pauses schedules after 60 days with no repository activity. Open Actions and re-enable the workflow |

---

## Facebook posting: what runs each day

Every daily run (after the website is updated) posts to the Facebook page:

| What | When | Settings |
|---|---|---|
| **Summary post** of the day's new positions | when the robot runs (only on days with new positions) | `pipeline/facebook.py` |
| **2 spotlight posts**, one position each (on quiet days: older positions that are still open, marked "Still open") | scheduled for about 8 pm US Eastern and 8 pm Nepal time | `pipeline/fbspotlight.py`: `SPOTLIGHTS_PER_DAY` (0 = off, 3 = adds a third at 3:30 pm Eastern) |
| **1 story** (busy day: "N new positions today"; quiet day: "Closing soon") | when the robot runs | `pipeline/fbstory.py` |

Scheduled spotlights show in **Meta Business Suite → Planner / Scheduled posts** before they go out; you can edit or delete them there.
The robot remembers what it has posted in `data/facebook.json`, so nothing is posted twice.

- **Stop the stories:** delete both `pipeline/fbstory.py` and `tests/test_story.py`. Everything else keeps working.
- **Stop the spotlights:** set `SPOTLIGHTS_PER_DAY = 0` in `pipeline/fbspotlight.py`.
### The weekly reel

Once a week (**Sunday, about 6-7 pm US Eastern**) the robot makes a 24-second vertical video and posts it to the page as a **Reel**: a hook ("115 new funded positions this week", or "closing soon" in a quiet week), the map lighting up, four position cards with deadline countdowns, and the website address. It uses the same two Facebook secrets as everything else (`FB_PAGE_ID`, `FB_PAGE_TOKEN`). The soft tune is generated by the program itself, so there is nothing to license; every word is also on screen for people watching without sound.

- **Look at it before it goes out (recommended the first time):** Actions → **Weekly Facebook reel** → **Run workflow** → leave "Preview only" ticked → **Run workflow**. After about 3 minutes open the run, scroll to **Artifacts** at the bottom and download `reel-preview`. Unzip it and play `reel-preview.mp4`.
- **Post one right now:** same button, but untick "Preview only".
- **Where the code is:** `pipeline/fbreel.py` (look and timing: `HOOK_S`, `MAP_S`, `CARD_S`, `CTA_S`; positions shown: `PICKS`; sound on or off: `AUDIO`). The workflow is `.github/workflows/reel.yml`. What went out is in `data/reels.json`, so the same positions are not shown twice within four weeks.
- **Stop the reels:** delete `.github/workflows/reel.yml`. Nothing else is affected.
- **If a reel fails:** the run shows a yellow warning (not a red X) and the website and daily posts carry on. The line in the log says why: `Facebook said 190` means the page token expired (see "Facebook posts stopped" below); `ffmpeg` problems are very rare and fix themselves on the next run.

- **Stop all Facebook posting:** delete the `FB_PAGE_TOKEN` secret (Settings → Secrets and variables → Actions). The website keeps updating.

---

## If something stops working

Start at the **Actions** tab. A green tick means the run worked; a red ✗ means a step failed. Click the run, then **update**, then the step with the ✗ to read what happened.

**The website didn't update today**
- GitHub often starts the scheduled run several hours late (sometimes 12+ hours). That's normal; check again later.
- Red ✗ at **Run tests**: something uploaded recently broke the code. Open the repository's commit history, find the last upload, and undo it by uploading the previous version of the same files (each file's **History** button shows old versions). The website keeps showing the last good list meanwhile.
- `[AI] Daily quota reached`: normal on busy days. The rest are checked tomorrow.
- `[BOARD] name: FAILED`: one job board didn't answer. Normal now and then; if the same board fails for weeks, its website changed.
- `API key not valid` (Gemini or Tavily): make a new key (see step 1 at the top) and paste it into the matching secret: Settings → Secrets and variables → Actions → click the secret → **Update secret**.

**Facebook posts or the weekly reel stopped (website still fine)**
The Facebook step is allowed to fail without stopping the website. Open the step **Post new positions to Facebook** in the run log:
- `Error validating access token`, `session has expired`, or `Facebook said 190`: the page token stopped working (this happens if the Facebook password changes, or the app's access is removed). Make a new **Page access token** for the page with the permissions `pages_manage_posts` and `pages_read_engagement` (Meta for Developers → your app → Graph API Explorer → choose the page → Generate; then make it long-lived with the Access Token Debugger → **Extend Access Token**). Paste it into the `FB_PAGE_TOKEN` secret (**Update secret**). The next run posts again.
- `Facebook story: skipped (...)` or `Facebook spotlight: failed`: only that one item failed; the summary still went out. If it repeats every day, the message after "skipped" says why.
- `Facebook: nothing new today, so no summary post.`: normal on quiet days (the spotlights and story still go out).

**Run it by hand any time:** Actions → **Daily update** → **Run workflow** → **Run workflow**. It never posts the same position twice.

---

## The web address

The site lives at **https://nareshkhanal.com.np/grad-assistantships-usa/** (the custom domain of the `Nishani53.github.io` repository). Old `nishani53.github.io/grad-assistantships-usa/...` links redirect there automatically, as long as that repository keeps its custom domain setting (Settings → Pages). The address used in pages, the sitemap and Facebook posts is `SITE_URL` in `pipeline/config.py`.

---

## Built to run unattended (checked December 2026)

These safeguards are in place so the robot keeps going for months without anyone looking:

- **GitHub's 60-day rule:** GitHub switches off scheduled robots in repositories with no activity for 60 days. The `keepalive` job in `update.yml` re-enables the workflow on every run, which restarts that count.
- **AI model retirement:** the robot picks the newest available Gemini "flash-lite" model on every run, so a retired model doesn't break it. If the AI fails entirely, keyword rules take over.
- **Library updates:** `requirements.txt` caps every library below its next major version, so a future release with breaking changes is never installed automatically.
- **GitHub action updates:** the workflows use `actions/checkout@v6` and `actions/setup-python@v6` (Node 24, current since 2026).
- **Dates:** the tests were run as if it were 2027, 2028 and 2029, including New Year and a leap day, so no test stops the robot because the year changed.
- **Saving:** if a file is uploaded while the robot runs, the robot merges it and tries again (up to 3 times). If saving still fails, the run shows a red ✗.
- **Reels:** the weekly workflow has its own tests, installs the video tool (`ffmpeg`) itself if the runner lacks it, uses the same push-retry as the daily run, and is re-enabled by the daily `keepalive` job. A failed reel only shows a warning.
- **Free limits:** about 30 web searches a day (Tavily free plan: 1,000 a month); old records trim themselves, so the data files don't grow forever.
- **Facebook:** Graph API version `v26.0` (from July 2026; Meta supports each version for about two years and then moves calls to the oldest supported version). The page token has no expiry date, but it stops working if the Facebook password changes or the account loses admin rights on the page; see "Facebook posts stopped" above.

### Once or twice a year (5 minutes)
1. **Actions** tab: are the latest runs green? If a run shows a yellow warning about deprecated versions, update the version numbers it names.
2. Open the website: is "updated" today's or yesterday's date?
3. Open the Facebook page: are there recent posts, a story, and a reel from last Sunday?
4. `.np` domain: answer any "Re Verification" email from the .np registry (hostmaster@mercantile.com.np) quickly, or the domain can be suspended. The website and job board both depend on it.
