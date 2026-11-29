# Data sources: what was checked and what is used

Checked on 2026-11-28 from the build machine (an Azure VM), with a descriptive
User-Agent, fetching only robots.txt, terms pages and a few sample files.

## Decision

**Use the NBA's official injury reports** (the PDFs the league posts for every
game day at `https://ak-static.cms.nba.com/referee/injury/`) as the only source.
They provide both inputs:

* **Absences.** Every player listed for a game, with a status (Out, Doubtful,
  Questionable, Probable, Available) and a reason (for example
  `Injury/Illness - Left Ankle; Sprain`). An absence ("stint") is a run of
  team games in which a player is listed Out (or Doubtful). It ends at the
  team's next game where he is not listed Out or Doubtful.
* **Team schedules.** Every game in a report carries its matchup (`CHA@WAS`).
  Collected over a season, this gives each team's game dates, including its
  **actual last game** (regular season, play-in or playoffs), which is the
  censoring date for absences still open at season end.

No basketball-reference, prosportstransactions or stats.nba.com data is used.

## Evidence per candidate

| Candidate | What we found | Verdict |
|---|---|---|
| **prosportstransactions.com** (the original project's source) | `robots.txt` and the home page both return **HTTP 403 with a Cloudflare "managed challenge"** ("Just a moment… Enable JavaScript and cookies to continue") to automated clients. Its terms could not be read the same way, and a web search found no published terms or reuse policy. | **Not used.** Getting past a bot challenge would mean working around the site's own access control. Its rules are also unknown. |
| **Official NBA injury reports** (`ak-static.cms.nba.com/referee/injury/…pdf`) | `robots.txt` on that host returns 200 and disallows only WordPress paths and query strings (`/wp-admin/`, `/wp-content/plugins/`, `/wp-content/uploads/`, `/*?*` …). It sets **`Crawl-Delay: 1`**. `/referee/injury/` is allowed. Sample PDFs load with HTTP 200 for 2019-01-10, 2019-03-15, 2020-08-10, 2021-12-25, 2024-01-15, 2025-12-15 and 2026-11-27. Days without a report return 403 (S3 "AccessDenied"). The archive starts during 2018-19: the full collection found the first report on **2018-12-17**. Every later season is complete from opening night (2026-11-28 was the last day checked). | **Used.** Polite collection, see below. |
| **NBA.com terms of use** (governs NBA sites, including the reports) | Read via the public page `https://www.nba.com/termsofuse`. Section 1 allows downloading material "to any single computer only for your personal, noncommercial use" and bars reproducing or republishing "Basketball Content" without written permission. Section 9 ("NBA Statistics") allows statistics for news reporting or private, non-commercial use with "prominent attribution to NBA.com". It requires consent for a product that "features a database" of "comprehensive, regularly updated statistics". The page has no clause about robots or scrapers. | Shapes what we publish. See "What gets published". |
| **stats.nba.com / cdn.nba.com / data.nba.com** (`nba_api` endpoints, schedule JSON) | From this host, `www.nba.com/robots.txt`, `stats.nba.com/robots.txt`, `cdn.nba.com/static/json/staticData/scheduleLeagueV2.json` and the `data.nba.com` schedule feed all return **Akamai "Access Denied" (403)**. A `stats.nba.com` API call timed out. | **Not used.** The host blocks us, and we don't work around that. Schedules come from the reports instead. |
| **basketball-reference.com** | `robots.txt` is readable (`Crawl-delay: 3`, many disallowed paths, and GPTBot banned). Sports-Reference's data-use policy restricts scraping and redistribution. | **Not used**, as briefed: nothing from it is republished. |
| **Openly licensed datasets** (Kaggle, GitHub) | The best known (ghopkins "NBA injuries 2010-2018/2020" on Kaggle, the `tylerferguson/NBAinjuries` R package) **stop in 2019-20**. They were scraped from prosportstransactions, and the search turned up no clear license on either page. `nbainjuries` (PyPI, MIT) is code that reads the same official PDFs, not a dataset, and asks users to respect NBA.com's terms. | **Not used.** They don't cover 2020-21 to 2026-27, and the licenses are unclear. |

## How collection is kept polite

* One request at a time, at least **1.1 s apart** (robots.txt `Crawl-Delay: 1`).
* User-Agent `NBA-Injury-Survival/1.0 (personal research; +https://github.com/rcorrie325/NBA-Injury-Survival)`.
* Only days inside a season window are requested (regular season start to just after the Finals, skipping the March to July 2020 suspension). Only the **latest report of each day** is kept, tried from the latest time slot back.
* Everything is **cached** on the data volume. A day is marked final three days after it passes, and is then never requested again, whether a report was found or not. After the first full run, a refresh fetches only the last few days.
* The job stops after five consecutive failures and leaves the last good data in place.

## What gets published

* **Not published:** the PDFs and the parsed per-player rows. They stay on the
  private data volume and are **never committed** to this repository. Test
  fixtures that need a real report are kept in a gitignored folder.
* **Published by the app and README:** only **aggregates**. These are
  Kaplan-Meier curves, medians, RMST, season-ending shares, counts and test
  results per injury category and season. The API has no per-player endpoint,
  and no injury note text is served.
* **Not published at all:** non-injury absences (illness, personal reasons,
  health and safety protocols, rest). They are put in a separate bucket and
  only counted.
* Attribution: "Source: official NBA injury reports (NBA.com)" appears on the
  page and in the API's `meta`.

This is a personal, non-commercial project. Republishing derived aggregates,
not the reports themselves, is our reading of the terms above. It is not
legal advice. If the NBA objects, the app can be taken down without affecting
the code.

## Known limits of the source

* **2018-19 is partial.** The archive starts in mid-season, so absences already
  in progress at a team's first archived game are dropped (their start is
  unknown).
* The reports describe **game availability**, not a formal injured list. Days
  out are counted from the first game missed to the first game back. A player
  who is waived while out looks "returned" unless he shows up Out for another
  team soon after (see the trade rule in the README).
* Some late games are still "NOT YET SUBMITTED" in the day's last report. Those
  team games count as games with unknown status: they neither extend nor end
  an absence.
