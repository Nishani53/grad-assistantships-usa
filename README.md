# Grad Assistantships USA
Add new posting 
https://github.com/Nishani53/grad-assistantships-usa/issues/new?template=paste-posting.yml

A free website that lists **MS, PhD and other graduate assistantships at US universities** in forestry, agriculture, soils, plant science, wildlife, fisheries, ecology, water, food, climate, GIS and related fields. It updates itself every day.

**New here? Read [SETUP.md](SETUP.md). It walks through everything step by step.**

## How it works

```
 Every day at about 5 am US Eastern, GitHub runs the robot (.github/workflows/update.yml):

 1. COLLECT   20+ job boards, society career centers, mailing-list archives, lab pages
              + about 30 Tavily web searches (rotating through ~40 topics)
              + positions visitors submit through GitHub Issues
              + links you add to data/add_urls.txt
              + LinkedIn posts you paste with the "Paste a posting" form (pipeline/paste.py,
                .github/workflows/paste.yml: one Gemini request each, no Tavily; see SETUP.md)
                       │
 2. FILTER    cheap keyword rules drop obvious non-graduate jobs (saves AI quota)
                       │
 3. CHECK     Gemini AI reads each NEW page once and returns every specific, open,
              US, related-field graduate position on it, with deadline, funding,
              eligibility and a short summary. (No key? keyword rules are used instead.)
                       │
 4. PUBLISH   data/listings.json + data/listings.csv  →  website (index.html)
              expired positions removed; published pages re-checked every week
                       │
 5. PAGES     every position gets its own page p/<id>/ with a share picture (pipeline/pages.py),
              so a link shared on LinkedIn, Facebook, X or WhatsApp shows that position.
              Positions that leave the list keep a "no longer listed" page for 6 months.
```

## Files

| Path | What it is |
|---|---|
| `index.html`, `assets/` | The website (plain HTML/CSS/JavaScript, no build step) |
| `pipeline/config.py` | **The file you will edit most:** job boards, search topics, daily limits |
| `pipeline/sources.py` | Reads job boards, web search and submitted links |
| `pipeline/ai.py` | The Gemini checker (prompt + structured answer format) |
| `pipeline/rules.py` | Keyword pre-filter and the no-AI fallback |
| `pipeline/store.py` | Builds listings, removes duplicates and expired positions, writes the data files |
| `pipeline/run.py` | Runs everything in order |
| `pipeline/paste.py` | "Paste a posting": turns a pasted LinkedIn post (text, screenshot or link) into a listing |
| `pipeline/pages.py`, `pipeline/present.py` | Each position's own page and share picture; plain-language funding and eligibility wording |
| `p/<id>/` | The position pages (written by the robot, do not edit by hand) |
| `assets/fields.json`, `assets/map.json` | Colour and icon for each research field; the map (Natural Earth, public domain) |
| `data/listings.json` | What the website shows (written by the robot) |
| `data/state.json` | The robot's memory of pages it has already checked |
| `data/report.json` | The last run's health report: which sources worked and the counts |
| `data/add_urls.txt` | Paste any posting URL here to have it checked |
| `data/pastes.json` | How many pasted postings used Gemini each day, and simpler listings waiting to be rewritten |
| `tests/` | Offline tests, run automatically before every update |

## Run it on your own computer (optional)

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -t .      # tests (no internet needed)
python -m pipeline.run --no-search --no-ai     # quick run with keyword rules only
python -m http.server 8000                     # then open http://localhost:8000
```

To use the AI and search locally, set `GEMINI_API_KEY` and `TAVILY_API_KEY` as environment variables first.

## Honest limits

- No tool can find every position. Many are only emailed to lists, shared on social media or posted as images.
- The AI can be wrong, so every card links to the original posting, and visitors can report problems.
- Some sites block robots or change their layout. `data/report.json` shows which sources failed each day.
