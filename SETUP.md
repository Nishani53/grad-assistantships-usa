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

Repository → **Issues** → **Labels** → **New label**: create `submission` and `listing-problem`.

## 7. Run it for the first time

Repository → **Actions** → **Daily update** → **Run workflow** → **Run workflow**.

- The first run checks many pages, so it can take 30–60 minutes.
- When it finishes with a green tick, open `data/report.json` to see which sources worked.
- Refresh your website.

After this, it runs by itself every morning.

---

## Everyday tasks

**Add a posting by hand.** Paste its URL on a new line in `data/add_urls.txt` and commit. Or use the "Submit a position" link on the website.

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

## Troubleshooting

| Problem | Fix |
|---|---|
| Run fails at "Save updated data" with a permission error | Do step 3 |
| `[SEARCH] TAVILY_API_KEY not set` or checker = rules | A secret is missing or misspelled (step 2) |
| `Tavily rejected the key` | Copy the key again from app.tavily.com |
| Gemini errors mentioning the model | Add a repository **variable** (not a secret) named `GEMINI_MODEL` with a model name from AI Studio, e.g. a "flash-lite" model |
| A board shows `FAILED` every day | Its website changed or blocks robots. Fix its URL in `config.py` or remove it |
| The daily runs stopped | GitHub pauses schedules after 60 days with no repository activity. Open Actions and re-enable the workflow |
