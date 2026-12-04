"""All the settings you are most likely to change live in this one file.

To add a new job board, add one entry to BOARDS.
To search for new topics, edit SEARCH_TOPICS.
"""

# ---------------------------------------------------------------------------
# Website / repository identity (used in the bot's User-Agent and on the site)
# ---------------------------------------------------------------------------
SITE_NAME = "Grad Assistantships USA"
SITE_URL = "https://nareshkhanal.com.np/grad-assistantships-usa/"   # where the website lives (ends with /)
REPO = "Nishani53/grad-assistantships-usa"                          # GitHub repository (for Report links)
KEEP_CLOSED_PAGES_DAYS = 180   # a position's own page says "no longer listed" this long after it leaves the list
USER_AGENT = (
    "GradAssistantshipsUSA-bot/2.0 (+free public index of US MS/PhD positions in "
    "agriculture, forestry and natural resources; see the GitHub repository for contact)"
)

# ---------------------------------------------------------------------------
# Daily budgets (keep these inside the free plans)
# ---------------------------------------------------------------------------
# Tavily free plan = 1,000 credits per month. 1 basic search = 1 credit.
# 30 searches/day * 31 days = 930 credits, leaving a small safety margin.
TAVILY_SEARCHES_PER_RUN = 26   # plus one search per SITE_SEARCHES entry (4) = 30 a day
TAVILY_RESULTS_PER_SEARCH = 10

# Gemini free tier: Flash-Lite models allow a few hundred requests per day.
# Pages are only checked once (results are cached), so after the first few
# days the robot uses far fewer than this.
AI_CHECKS_PER_RUN = 220
AI_REQUESTS_PER_MINUTE = 12          # stay under the free per-minute limit
AI_MIN_CONFIDENCE = 0.6              # AI must be at least this sure to publish

# "Paste a posting" (positions you copy from LinkedIn and other places the robot cannot open).
# Each pasted posting uses ONE Gemini request (text and pictures together) and no Tavily searches.
PASTE_AI_PER_DAY = 10                # at most this many pasted postings use Gemini per day; more wait for tomorrow
PASTE_MIN_CONFIDENCE = 0.4           # you vouch for pasted posts, so the AI may be a little less sure

# How long things live
RECHECK_PUBLISHED_AFTER_DAYS = 7      # re-open published pages weekly
RECHECK_REJECTED_AFTER_DAYS = 45      # pages can change (e.g. a lab adds a position)
MAX_AGE_WITHOUT_DEADLINE_DAYS = 120   # "open until filled" postings drop off after this
KEEP_AFTER_DEADLINE_DAYS = 120        # past-deadline positions stay in the "Past deadline" tab this long
                                      # (labs often still accept late applicants)
MAX_PENDING = 1500                    # cap on the waiting-to-be-checked queue

# ---------------------------------------------------------------------------
# Research fields shown on the website (the AI picks one of these)
# ---------------------------------------------------------------------------
FIELDS = [
    "Forestry & Forest Ecology",
    "Wildlife & Fisheries",
    "Ecology & Conservation",
    "Agronomy & Crop Science",
    "Soil Science",
    "Plant Science, Breeding & Genetics",
    "Plant Pathology, Entomology & Weed Science",
    "Horticulture",
    "Animal, Dairy & Poultry Science",
    "Food Science & Nutrition",
    "Water, Hydrology & Watersheds",
    "Remote Sensing, GIS & Data Science",
    "Climate, Carbon & Environmental Science",
    "Agricultural & Resource Economics, Policy",
    "Rangeland & Grassland Science",
    "Agricultural & Biological Engineering",
    "Other related field",
]

# ---------------------------------------------------------------------------
# Known job boards and pages that are checked every day.
#
# kind:
#   "tamu"     - special parser for the Texas A&M Natural Resources Job Board
#   "rss"      - an RSS/Atom feed
#   "links"    - a web page; every link whose URL matches link_pattern (a
#                regular expression) is treated as one posting
#   "page"     - a single page (e.g. a lab's "open positions" page); the whole
#                page is sent to the checker as one candidate
# mixed: True if the board also lists non-graduate jobs. For mixed boards a
#        link title must look graduate-related before we spend an AI check.
# ---------------------------------------------------------------------------
BOARDS = [
    # --- Large multi-university boards -------------------------------------
    dict(name="Texas A&M Natural Resources Job Board", kind="tamu",
         url="https://jobs.rwfm.tamu.edu/search/?PageSize=50&PageNum={page}", pages=6, mixed=True),
    dict(name="UGA Warnell Job Board", kind="links",
         url="https://warnell.uga.edu/resources/job-board/", link_pattern=r"warnell\.uga\.edu/[a-z0-9-]{12,}$", mixed=True),
    dict(name="Raven's Roles (Graduate)", kind="links",
         url="https://www.ravensroles.com/graduate", link_pattern=r"ravensroles\.com/.+", mixed=False),
    dict(name="Conservation Job Board", kind="rss",
         url="https://www.conservationjobboard.com/rss", mixed=True),
    dict(name="Oregon State Forestry Job Board", kind="links",
         url="https://jobs.forestry.oregonstate.edu/", link_pattern=r"jobs\.forestry\.oregonstate\.edu/(?:job|node|jobs)/.+", mixed=True),
    dict(name="Michigan State Forestry Jobs", kind="links",
         url="https://www.canr.msu.edu/for/jobs/", link_pattern=r"canr\.msu\.edu/.+", mixed=True),
    dict(name="Purdue FNR Job Board", kind="links",
         url="https://ag.purdue.edu/department/fnr/undergraduate/careers/job-board-list/index.html",
         link_pattern=r"purdue\.edu/.+", mixed=True),

    # --- Professional society career centers --------------------------------
    dict(name="APS Plant Pathology Jobs", kind="links",
         url="https://jobs.apsnet.org/jobs", link_pattern=r"/job/", mixed=True),
    dict(name="APS Graduate Research Jobs", kind="links",
         url="https://jobs.apsnet.org/q-graduate-research-assistant-jobs.html", link_pattern=r"/job/", mixed=True),

    # --- Mailing-list archives (very high volume of graduate positions) -----
    dict(name="ECOLOG-L (Ecological Society of America list)", kind="links",
         url="https://www.mail-archive.com/ecolog-l@community.esa.org/maillist.html",
         link_pattern=r"mail-archive\.com/ecolog-l@community\.esa\.org/msg\d+\.html", mixed=True),
    dict(name="EvolDir Graduate Positions", kind="links",
         url="https://evol.mcmaster.ca/brian/GradPositions.html",
         link_pattern=r"evol\.mcmaster\.ca/.+", mixed=False),

    # --- Individual departments and labs ------------------------------------
    dict(name="University of Maine Forest Resources", kind="page",
         url="https://forest.umaine.edu/graduate-programs/available-assistantships/"),
    dict(name="University of Maine Cooperative Fish & Wildlife Unit", kind="page",
         url="https://umaine.edu/mainecoopunit/positions-available/"),
    dict(name="Clemson Plant & Environmental Sciences", kind="page",
         url="https://www.clemson.edu/cafls/plant-environmental-sciences/students/assistantships.html"),
    dict(name="Kansas State Urban Food Systems", kind="page",
         url="https://olathe.k-state.edu/research/urban-food/employment/"),
    dict(name="Penn State Plant Science", kind="page",
         url="https://plantscience.psu.edu/graduate/funding-opportunities/assistantships"),
    dict(name="Auburn Forestry, Wildlife & Environment", kind="page",
         url="https://cfwe.auburn.edu/research-assistantships-and-positions/"),
    dict(name="NCSU Plant Phenomics Lab", kind="page",
         url="https://jingzhang.wordpress.ncsu.edu/opportunities/"),
    dict(name="University of Florida Forest, Fisheries & Geomatics", kind="page",
         url="https://ffgs.ifas.ufl.edu/jobs/Assistantship-Student"),
    dict(name="Virginia Tech Sustainable Biomaterials", kind="page",
         url="https://sbio.vt.edu/graduate/department-graduate-opportunities.html"),
    dict(name="UConn EEB Job Opportunities List", kind="links",
         url="https://eeb.uconn.edu/category/opportunities/", link_pattern=r"eeb\.uconn\.edu/20\d\d/", mixed=True),

    # --- Canada ----------------------------------------------------------------
    dict(name="Canadian Society for Ecology and Evolution Job Board", kind="links",
         url="https://csee-scee.ca/job-board", link_pattern=r"csee-scee\.ca/(?:fr/)?job/", mixed=True),
    dict(name="Canadian Society of Zoologists Job Postings", kind="links",
         url="https://www.csz-scz.ca/job-postings", link_pattern=r"csz-scz\.ca/job-postings/.+", mixed=True),
    dict(name="Canadian Society of Soil Science Opportunities", kind="page",
         url="https://csss.ca/professional-and-graduate-student-opportunities/"),
    dict(name="Entomological Society of Canada Opportunities", kind="page",
         url="https://esc-sec.ca/opportunities-2/"),
    dict(name="University of Alberta ALES Graduate Positions", kind="page",
         url="https://gradpositions.ales.ualberta.ca/"),
    dict(name="UBC Forestry Career Opportunities", kind="page",
         url="https://forestry.ubc.ca/category/career-opportunities"),
]

# Job boards that block robots: their postings are reached through web search
# restricted to that site (each costs 1 Tavily credit per day).
SITE_SEARCHES = [
    dict(name="The Wildlife Society Career Center", domain="careers.wildlife.org", query="graduate assistantship MS PhD"),
    dict(name="ASA-CSSA-SSSA Career Center", domain="careers.careerplacement.org", query="graduate assistantship MS PhD"),
    dict(name="Society of American Foresters Career Center", domain="careercenter.eforester.org", query="graduate assistantship MS PhD"),
    dict(name="American Fisheries Society Job Board", domain="jobs.fisheries.org", query="graduate assistantship MS PhD"),
]

# ---------------------------------------------------------------------------
# Web search (Tavily). Each day the robot rotates through these topics so
# that every field gets searched every few days.
# ---------------------------------------------------------------------------
SEARCH_TOPICS = [
    "forestry", "forest ecology", "silviculture", "forest biometrics remote sensing",
    "wildlife ecology", "fisheries science", "conservation biology", "wetland ecology",
    "agronomy", "crop science", "soil science", "soil carbon", "plant breeding",
    "plant genetics genomics", "plant pathology", "entomology", "weed science",
    "horticulture", "animal science", "dairy science", "poultry science",
    "food science", "agricultural economics", "natural resource economics",
    "hydrology watershed", "irrigation water resources", "GIS remote sensing agriculture",
    "precision agriculture", "climate change ecology", "biogeochemistry",
    "rangeland ecology", "agroecology sustainable agriculture", "agricultural engineering",
    "urban forestry", "fire ecology", "invasive species", "pollinator ecology",
    "aquaculture", "environmental science", "ecosystem ecology",
]
SEARCH_PATTERNS = [
    '"graduate research assistantship" {topic}',
    '"PhD assistantship" {topic}',
    '"MS assistantship" {topic}',
    '"graduate assistantship" {topic} university',
    '"PhD position" {topic} university USA',
    '"M.S. position" {topic} university',
    'recruiting graduate students {topic} lab',
    '"MSc position" {topic} Canada university',
    '"graduate student position" {topic} Canada',
]
# Sites that are never real postings or are copies of postings elsewhere.
SEARCH_EXCLUDE_DOMAINS = [
    "linkedin.com", "indeed.com", "glassdoor.com", "ziprecruiter.com", "wikipedia.org",
    "findaphd.com", "phdportal.com", "facebook.com", "instagram.com", "x.com", "twitter.com",
    "reddit.com", "youtube.com", "quora.com", "researchgate.net", "scholarshipdb.net",
]
