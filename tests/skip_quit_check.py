"""
Skip, Quit, round length and random spread, in a real browser:
  - the Skip / Quit bar shows only while a game is running
  - Skip shows the answer, scores nothing and costs no life (Bible Trivia, Bible Characters,
    multiple choice, typed answers); in one-passage games it loads a different passage
  - Quit asks first, then returns home without saving the round
  - round length: Easy 5, Medium 8, Hard 12 (Bible Trivia, Who Said It, Bible Characters)
  - random rounds spread across many books, with both Testaments for the whole Bible
  - Story Builder keeps the same story while cards are moved
"""
import os
from playwright.sync_api import sync_playwright
URL = os.environ.get("WORDPLAY_URL", "http://localhost:8800/index.html")
results = []
def check(name, ok, detail=""):
    results.append(ok); print(("PASS " if ok else "FAIL ") + name + ("" if ok or not detail else "  - " + str(detail)))

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(); errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(URL, wait_until="networkidle")
    pg.fill("#pf-name", "Skipper"); pg.click("#pf-save"); pg.wait_for_selector(".gcard")
    pg.wait_for_function("WHO_SAID.length > 50 && BIBLE_QUIZ.length > 100")

    bar_shown = lambda: pg.evaluate("document.getElementById('gamebar').classList.contains('show')")
    skip_enabled = lambda: pg.evaluate("!document.getElementById('gb-skip').disabled")

    def start(title, fmt, scope="all", level="medium", books=None):
        pg.evaluate(f"""() => {{
            DB.settings.level = {level!r};
            pickingGame = GAMES.findIndex(g => g.title === {title!r});
            pickingFormat = {fmt!r};
            startScope({scope!r}, {books or []!r});
        }}""")
        pg.wait_for_timeout(150)

    check("bar is hidden on the home screen", not bar_shown())

    # ---- round length by level ----
    sizes_ok = True; detail = []
    for level, n in [("easy", 5), ("medium", 8), ("hard", 12)]:
        start("Bible Trivia", "choose", level=level)
        t = pg.evaluate("bq.deck.length")
        start("Bible Characters", "choose", level=level)
        c = pg.evaluate("bc.deck.length")
        w = pg.evaluate(f"(DB.settings.level = {level!r}, pickMany(WHO_SAID, roundSize()).length)")
        if (t, c, w) != (n, n, n):
            sizes_ok = False; detail.append(f"{level}: trivia {t}, characters {c}, who {w}")
    check("rounds are 5 (Easy), 8 (Medium) and 12 (Hard)", sizes_ok, "; ".join(detail))

    # ---- random spread across books ----
    spread = pg.evaluate("""() => {
        DB.settings.level = 'medium'; startScope('all', []);
        let books = 0, both = 0, runs = 200;
        for(let r = 0; r < runs; r++){
            const d = quizDeck();
            books += new Set(d.map(q => q.book)).size;
            const t = new Set(d.map(q => isNT(q.book) ? 'NT' : 'OT'));
            if(t.size === 2) both++;
        }
        return { avgBooks: books / runs, both: both / runs };
    }""")
    check("whole-Bible trivia: each round of 8 uses 8 different books", spread["avgBooks"] >= 7.9, spread)
    check("whole-Bible trivia: every round has Old and New Testament questions", spread["both"] == 1.0, spread)
    who = pg.evaluate("""() => {
        startScope('all', []); let books = 0, runs = 100;
        for(let r = 0; r < runs; r++){ books += new Set(pickMany(WHO_SAID, 8).map(q => q.book)).size; }
        return books / runs;
    }""")
    check("whole-Bible Who Said It: rounds of 8 use about 8 books", who >= 7.5, who)
    nt = pg.evaluate("""() => {
        startScope('NT', []); let ok = true, books = 0;
        for(let r = 0; r < 50; r++){ const d = quizDeck(); ok = ok && d.every(q => isNT(q.book)); books += new Set(d.map(q => q.book)).size; }
        return { ok, avg: books / 50 };
    }""")
    check("New Testament rounds stay in the NT and spread across books", nt["ok"] and nt["avg"] >= 7.5, nt)
    fresh = pg.evaluate("""() => {
        startScope('books', ['Ruth']);
        const a = pickMany(BIBLE_QUIZ.filter(q => q.book === 'Ruth'), 3).map(itemKey);
        const b = pickMany(BIBLE_QUIZ.filter(q => q.book === 'Ruth'), 3).map(itemKey);
        return { overlap: a.filter(k => b.includes(k)).length, total: BIBLE_QUIZ.filter(q => q.book === 'Ruth').length };
    }""")
    check("a second round avoids questions just seen (when the book has enough)", fresh["total"] < 6 or fresh["overlap"] == 0, fresh)

    # ---- Bible Trivia: Skip costs no life ----
    start("Bible Trivia", "choose", level="medium")
    check("bar is shown during a game", bar_shown())
    pg.click("#bq-go")
    check("Skip is available on a trivia question", skip_enabled())
    lives = pg.evaluate("bq.lives")
    pg.click("#gb-skip")
    fb = pg.inner_text("#bq-fb")
    check("trivia Skip shows 'Skipped' and the answer", "Skipped" in fb and pg.locator("#bq-opts .correct").count() == 1, fb)
    check("trivia Skip costs no life and scores nothing", pg.evaluate("bq.lives") == lives and pg.evaluate("bq.correct") == 0)
    check("Skip is disabled once the question is answered", not skip_enabled())
    pg.click("#bq-next")
    check("Skip is available again on the next question", skip_enabled())

    # ---- Quit: confirm, then home without saving ----
    sessions = pg.evaluate("DB.sessions.length")
    pg.click("#gb-quit")
    check("Quit asks first", pg.locator("#qc").count() == 1)
    pg.click("#qc-no")
    check("Keep playing closes the question and stays in the game", pg.locator("#qc").count() == 0 and pg.locator("#bq-opts").count() == 1)
    pg.click("#gb-quit"); pg.click("#qc-yes")
    pg.wait_for_selector(".gcard")
    check("Quit returns to the home screen", pg.locator(".gcard").count() > 0)
    check("Quit hides the bar", not bar_shown())
    check("Quit saves nothing", pg.evaluate("DB.sessions.length") == sessions)

    # ---- multiple-choice runner (Who Said It, choose) ----
    start("Who Said It", "choose")
    pg.click("#start-w")
    pg.click("#gb-skip")
    check("Who Said It Skip shows the answer", "Skipped" in pg.inner_text("#fb") and pg.locator("#opts .correct").count() == 1)

    # ---- typed answers (Who Said It, type) ----
    start("Who Said It", "text")
    pg.click("#ti-go")
    pg.click("#gb-skip")
    check("typed-answer Skip shows the answer", "Skipped" in pg.inner_text("#tx-fb") and "The answer was" in pg.inner_text("#tx-fb"))

    # ---- Bible Characters (choose and type) ----
    start("Bible Characters", "choose")
    pg.click("#bc-go")
    lives = pg.evaluate("bc.lives")
    pg.click("#gb-skip")
    check("Characters Skip shows the answer and costs no life",
          "Skipped" in pg.inner_text("#stage") and pg.evaluate("bc.lives") == lives and pg.evaluate("bc.points") == 0)
    start("Bible Characters", "text")
    pg.click("#ti-go")
    pg.click("#gb-skip")
    check("Characters (type) Skip shows the answer", "Skipped" in pg.inner_text("#tc-fb") and pg.locator("#tc-next").count() == 1)

    # ---- one-passage game: Skip loads a different passage ----
    start("Memory Verse", "blanks", scope="NT")
    before = pg.inner_text("#stage h2")
    check("Skip is available in Memory Verse", skip_enabled())
    pg.click("#gb-skip"); pg.wait_for_timeout(150)
    after = pg.inner_text("#stage h2")
    check("Memory Verse Skip loads a different verse", before != after, f"{before} -> {after}")
    check("Skip stays available for another try", skip_enabled())

    # ---- Story Builder keeps its story while cards move ----
    start("Story Builder", "cards")
    title = pg.inner_text("#stage h2")
    pg.locator(".order-row button", has_text="Down").first.click()
    pg.locator(".order-row button", has_text="Down").first.click()
    check("Story Builder keeps the same story while cards are moved", pg.inner_text("#stage h2") == title)

    # ---- finishing a game hides the bar ----
    start("Who Said It", "choose", level="easy")
    pg.click("#start-w")
    for _ in range(5):
        pg.locator("#opts button").first.click(); pg.click("#nextq")
    check("Heart and Hands screen has nothing to skip", not skip_enabled())
    pg.click("#cont")
    check("the result screen hides the bar", not bar_shown())

    check("no page errors", not errors, errors)
    b.close()

print(f"{sum(results)}/{len(results)} checks passed")
raise SystemExit(0 if all(results) else 1)
