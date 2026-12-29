"""The "Email the professor" helper on every position page: a short, polite draft that asks what the posting leaves out.

Everything happens in the visitor's browser and their own email program. The website sends nothing.
"""
from __future__ import annotations

import html
import re
from urllib.parse import quote

CONTACT = "nk@nareshkhanal.com.np"        # problem reports from students arrive here
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
esc = html.escape


def greeting(advisor: str) -> str:
    """'Dear Dr. Diane Orihel,'. Full names are used, because guessing which part is the family name goes wrong."""
    names = [n.strip(" .;") for n in re.split(r",|;|&|\band\b|/", advisor or "")]
    names = [n for n in names if n]
    ok = names and all(re.fullmatch(r"(?:(?:Dr|Prof|Professor)\.? )?[^\W\d_][\w.'’()\- ]{1,48}", n) and n[0].isupper()
                       and not re.search(r"\b(posting|lab|group|faculty|department|committee|various|multiple|tbd|not)\b", n, re.I)
                       for n in names)
    if not ok or len(names) > 3:
        return "Dear Professor," if len(names) < 2 else "Dear Professors,"
    names = [n if re.match(r"(Dr|Prof|Professor)\b", n) else f"Dr. {n}" for n in names]
    return "Dear " + (names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]) + ","


def questions(x: dict, left: int | None) -> list[tuple[str, str]]:
    """(label for the tick box, line in the email) for each thing the posting does not say."""
    out = []
    if left is not None and left < 0:
        out.append(("If a late application is possible", "Would you still consider a late application?"))
    elif left is None:
        out.append(("If it is still open", "Is the position still open, and is there a date by which I should apply?"))
    if (x.get("international") or "Not stated") == "Not stated":
        out.append(("If international students can apply", "Is it open to international applicants?"))
    if not x.get("stipend"):
        out.append(("What the funding covers", "Could you tell me what the funding covers, such as tuition and a stipend?"))
    return out


def letter(x: dict, left: int | None) -> str:
    qs = [q for _, q in questions(x, left)]
    lines = [greeting(x.get("advisor", "")), "",
             f'My name is [your name], and I am [your degree and university]. I read about "{x["title"]}" at '
             f'{x.get("university") or "your university"}, and I am very interested in it.', "",
             "[One or two sentences about a project of yours that connects to this work.]", ""]
    if qs:
        lines += ["May I ask:"] + [f"- {q}" for q in qs] + [""]
    return "\n".join(lines + ["My CV is attached. Thank you for your time.", "", "Kind regards,", "[your name]"])


def helper(x: dict, left: int | None) -> str:
    found = sorted(set(EMAIL.findall(x.get("how_to_apply") or "")))
    to = found[0] if len(found) == 1 else ""
    subject, body = f"Question about {x['title']}"[:150], letter(x, left)
    mail = f"mailto:{quote(to, safe='@')}?subject={quote(subject)}&body={quote(body)}".replace("%0A", "%0D%0A")
    ticks = "".join(f'<label><input type="checkbox" checked data-q="{esc(q)}"> {esc(label)}</label>' for label, q in questions(x, left))
    where = (f'To: <b>{esc(to)}</b>, from the posting. Follow its instructions if it asks for something different.' if to else
             'You will find their email address in the full posting or on their university page.')
    return f"""<details class="mailer" data-to="{esc(to)}" data-subject="{esc(subject)}">
      <summary><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="m3.5 7 8.5 6 8.5-6"/></svg>
        <span><b>Email the professor first</b><span>Here is a polite draft. It asks what the posting doesn't say.</span></span></summary>
      <div class="mailer-in">
        <div class="mailer-fields">
          <label>Your name<input type="text" data-fill="[your name]" autocomplete="name" placeholder="Your name"></label>
          <label>Your degree and university<input type="text" data-fill="[your degree and university]" placeholder="a final-year BSc student at ..."></label>
          <label>A project of yours that connects to this work<textarea rows="3" data-fill="[One or two sentences about a project of yours that connects to this work.]" placeholder="For my thesis, I ..."></textarea></label>
          {f'<fieldset><legend>Ask about</legend>{ticks}</fieldset>' if ticks else ''}
        </div>
        <div>
          <pre class="mailer-text" tabindex="0" aria-label="Your email">{esc(body)}</pre>
          <p class="mailer-where">{where} Remember to attach your CV.</p>
          <p class="mailer-go"><a class="btn btn-primary" data-mail href="{esc(mail)}">Open in my email</a><a class="btn" data-gmail hidden target="_blank" rel="noopener" href="#">Open in Gmail</a><button class="btn" type="button" data-mailcopy hidden>Copy</button></p>
          <p class="mailer-note">Nothing is sent from this website. What you type stays on your device.</p>
        </div>
      </div>
    </details>"""


SOP = """<a class="soplink" href="../../sop-help.html"><b>Writing your statement of purpose?</b> Get a free guide, a draft check and personal feedback</a>"""


def problem_link(x: dict, url: str) -> str:
    body = (f"Hello Naresh,\n\nI found a problem with this position:\n{x['title']}\n{url}\n\n"
            "What is wrong (for example: filled, closed, wrong deadline, link does not work):\n\n")
    return f"mailto:{CONTACT}?subject={quote('Problem with a position: ' + x['title'][:110])}&body={quote(body)}".replace("%0A", "%0D%0A")
