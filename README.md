# Days Out: NBA injury survival

**How long do injuries keep NBA players off the floor, and does it depend more on the body part or on the diagnosis?**

This project follows every injury absence in the NBA's official injury reports from the 2018-19 season to today. Each absence runs from the first game a player misses to his first game back, and the absences are analysed as survival data: Kaplan-Meier curves, median days out, restricted mean survival time (RMST) and log-rank tests. A small web app lets you pick body parts, diagnoses and seasons and compare the curves.

It is inspired by **[Ayush Batra's 2023 analysis](https://github.com/AyushBatra01/Survival-Analysis)** ("A survival analysis of NBA injuries", 2018-19 to 2022-23). The idea and the general method come from there. Everything here is written from scratch, with a different data source, corrected statistics and data through the current season. See [What changed from the original](#what-changed-from-the-original).

## Findings

From the first full run (data as of **2026-11-27**: 9 seasons, 20,248 team games and **8,489 injury absences** analysed).

| Diagnosis at the first game missed | Absences | Median days out (95% CI) | Mean days, first 180 (RMST) | Still out at 30 days | Season-ending |
|---|---:|---:|---:|---:|---:|
| Tear / rupture | 78 | **65** (46–111) | 88.8 | 76% | 45.3% |
| Dislocation | 31 | 19 (8–35) | 51.6 | 38% | 22.6% |
| Surgery | 63 | 8 (3–27) | 38.8 | 34% | 23.0% |
| Fracture | 184 | **27** (26–33) | 36.7 | 45% | 18.9% |
| Strain | 781 | 9 (9–11) | 16.1 | 15% | 8.7% |
| Sprain | 1,758 | 6 (5–6) | 14.7 | 12% | 9.5% |
| Soreness | 2,929 | 4 (3–4) | 10.7 | 7% | 7.2% |
| All injuries | 8,489 | 4 (4–4) | 13.1 | 10% | 8.2% |

* **The diagnosis matters far more than the body part.** Among diagnoses, 56 of 66 pairwise log-rank tests are significant after Holm's correction. Among the 19 body parts with at least 30 absences, only 31 of 171 pairs are. Knee and ankle absences are statistically indistinguishable (log-rank p = 0.97). So are hamstring and calf (p = 0.47) and Achilles and knee (p = 0.66): most absences at every body part are short "soreness" or "sprain" listings.
* **Tears are in a class of their own.** The median is 65 days, and 45% of tears were still keeping the player out when his team's season ended. Knee tears (36 absences) have no median at all, because the curve never falls below 50% within the season: 68% were season-ending. That matches the original's headline that ligament and tendon tears take longest.
* **Fractures** last about four weeks (median 27 days), and roughly one in five ends the season. **Strains** last longer than **sprains** (median 9 vs 6 days, p < 0.001).
* **Most absences are short.** The overall median is 4 days, about two games, and only 10% of absences last beyond 30 days.
* A **Cox model** (body part, diagnosis, season; concordance 0.64) points the same way. Compared with an ankle sprain, the hazard ratio of returning is 0.24 for a tear and 0.45 for a fracture. But the proportional-hazards assumption **fails** for 16 of its 38 terms (Schoenfeld test), so the hazard ratios are only rough averages. The Kaplan-Meier curves are the primary result.

### Compared with the original

The original summarised with means and season-ending shares by severity, so the numbers line up broadly:

| | Original (2018-19 to 2022-23, prosportstransactions) | This rebuild (2018-19 to 2026-27, official reports) |
|---|---|---|
| Torn | mean 73 days (non-season-ending), 69% season-ending | median 65 days, RMST 89, 45% season-ending |
| Fracture | mean 32 days, 19% season-ending | median 27, RMST 37, 19% season-ending |
| Strained | mean 15 days, 9% | median 9, RMST 16, 9% |
| Sprained | mean 12 days, 8% | median 6, RMST 15, 10% |
| Surgery | mean 61 days, 26% | median 8, RMST 39, 23% |

The differences come from definitions, not errors:

* **Means vs medians.** The original's means over non-season-ending stints exclude exactly the longest cases. Our medians and RMST use every absence, with censoring.
* **Fewer season-ending tears.** Absences already under way on opening night are left out here, because their start date is unknown (left truncation). The original counted, for example, a player "placed on IL" in September with a torn Achilles. Many long tears start in the offseason, so they drop out.
* **"Surgery" means something different.** We classify each absence by the reason at its *first* game, so that later updates can't bias long absences. Surgeries that show up at the first game are often minor in-season procedures (a finger, a knee scope). The original's "surgery" placements were mostly major operations.
* **Source.** The original used prosportstransactions' injured-list entries. We use the league's own game-by-game availability, which also records one-game absences.

## Methods

* **Data.** The NBA publishes an [official injury report](https://official.nba.com/nba-injury-report-2025-26-season/) for each game day. It lists every player's status (Out, Doubtful, Questionable, Probable, Available) and a reason. We use the last report of each day. The archive starts on 2018-12-17, so 2018-19 is partial, and every later season is complete from opening night. The matchups in the same reports give every team's game dates, including its actual last game. See [docs/data-sources.md](docs/data-sources.md).
* **Team games.** Each (team, date) is a team game. Its status is *known* if some report lists the team as submitted for that game, and *unknown* if the team is still "NOT YET SUBMITTED" in every report (0.4% of team games). We use the latest report in which the team was submitted. Next-day previews are used only when a day's own report is missing.
* **An absence (stint).** It starts at the first team game where the player is listed **Out** or **Doubtful** for an injury reason. It continues through later games where he is still out. Games with unknown status are skipped. It **ends (event)** at the first later known team game where he is not out (not listed, or Questionable, Probable or Available). *Days out* = return date − start date, in calendar days.
* **Trades.** If a player turns up out for another team within 21 days of his last out game (and within 10 days of the apparent "return"), with the same body part, the stint continues on the new team.
* **Censoring (exact).** An absence still open after the team's last game of the season is right-censored at **that game**: days = last game − start, with nothing added. An absence still open today is censored at the data date (`data_as_of`). The March to July 2020 suspension splits 2019-20 into two segments: absences open at the pause are censored at the team's last game before it. Absences already under way at a team's first game of a season or segment (opening night, the 2020 restart, the first archived 2018-19 report) have unknown starts. They are flagged *carried in* and excluded (507 absences).
* **Exclusions.** G League assignments, two-way designations, trade-pending and suspension entries are roster moves, not absences. Illness, personal reasons, health and safety protocols, rest and reconditioning go in a separate **non-injury** bucket (3,025 absences). They are counted, but never charted or published in detail.
* **Classifier.** [`nba_injury/classify.py`](nba_injury/classify.py) maps a reason to a body part (20 regions) and a diagnosis by ordered regular-expression rules ("Left Achilles; Soreness" is Achilles, not ankle). The diagnosis follows a fixed priority: tear > surgery > fracture > dislocation > sprain > strain > concussion > contusion > inflammation > soreness > rehab > management. A stint is classified by its first reason, or by the first reason within its first three out games that names a body part or diagnosis.
* **Statistics** ([`nba_injury/analysis.py`](nba_injury/analysis.py), with `lifelines` 0.30):
  * Kaplan-Meier estimates with 95% pointwise confidence intervals (Greenwood, log(-log)).
  * The median days out comes with a CI from the band crossings, and is "not reached" when the curve stays above 50%.
  * RMST to 180 days, computed in closed form from the step function, with the Greenwood-type standard error Σ A_j² d_j / (n_j(n_j − d_j)). lifelines' `return_variance` is not used: it gives the spread of min(T, 180), not the standard error of the estimate, and it is slow.
  * Pairwise `logrank_test` with Holm-adjusted p-values (Benjamini-Hochberg also reported), plus `multivariate_logrank_test` across all selected groups. Overlapping groups (such as "Knee" and "Sprain") are not tested against each other.
  * A Cox PH model with a Schoenfeld-residual proportional-hazards test.

### Caveats

* This measures **game availability**, not a formal injured list. A player waived while out looks "returned", unless he reappears out for another team soon after.
* "Questionable" ends an absence. This follows the league's own status (questionable players usually play), but a few late scratches are missed. About 8% of absences end and restart at the very next game. That is mostly injury management on back-to-backs, which the reports record as separate absences.
* Same-name players are told apart only by team and timing.
* Reason texts are free-form. Rare diagnoses fall into "Unspecified" (40 absences by body part, 159 by diagnosis).

## What changed from the original

[Ayush Batra's notebook](https://github.com/AyushBatra01/Survival-Analysis) (no license, so all rights reserved) asked this question first, and this project credits it as the inspiration. None of its code, text or CSVs is used here. This rebuild fixes four statistical problems in it:

| Original | Here |
|---|---|
| The log-rank at-risk counts were carried forward without subtracting events and censorings, which biases the test. | `lifelines` builds the risk sets. A hand-checked test asserts that at-risk counts drop after both events and censorings (`tests/test_statistics.py::test_km_at_risk_drops_events_and_censorings`). |
| A crude Σ(O−E)²/E statistic. | The exact log-rank chi-squared (O−E)²/V with the hypergeometric variance. It is checked by hand against a 6-observation example (2.244, where the crude formula gives 1.571). |
| "Area under the curve" dropped the area after the last observed time. | RMST to a fixed 180-day horizon, carrying the last curve value to the horizon. A test asserts RMST = 7.0 where the truncated area would be 2.33. |
| Censoring dates two days after the team's last game. | Censored on the team's **actual last game**, taken from the matchups in the reports. Tests assert the exact day count. |

It also adds: the league's own data through the current season, confidence intervals, multiple-comparison adjustment, a Cox model with an honest PH check, left-truncation handling, trade linking, and the non-injury bucket.

## Data sources and terms

Only the **official NBA injury reports** (`ak-static.cms.nba.com/referee/injury/`) are used. That host's robots.txt allows the path and asks for `Crawl-Delay: 1`. prosportstransactions.com puts automated clients behind a Cloudflare bot challenge. stats.nba.com and cdn.nba.com refuse this host. basketball-reference restricts reuse. The full evidence is in [docs/data-sources.md](docs/data-sources.md).

* Collection is polite: one request at a time, at least 1.1 s apart, with a descriptive User-Agent. Every response is cached, and finished days are never requested again. The first run made about 3,500 requests in an hour. Daily refreshes make a handful.
* The PDFs and the parsed per-player rows stay on the private data volume. **They are not in this repository and are not served by the app.** The API serves only aggregates (curves, summaries and tests per group), and has no per-player endpoint.
* Credit: "Source: official NBA injury reports (NBA.com)" appears on the page and in `/api/meta`.

## Run it

```bash
docker compose up -d --build          # app on http://127.0.0.1:18100
docker compose logs -f refresh        # the first collection takes about an hour
```

* **`app`** runs FastAPI and serves the built front end on the same origin. It runs as a non-root user with a read-only root filesystem, and mounts the data volume read-only.
* **`refresh`** uses the same image with `python -m nba_injury.refresh --loop`. It refreshes daily at 10:00 UTC in season and on Mondays in the offseason, collecting only days that aren't final yet. It rebuilds and validates (all 30 teams, games per team, a stint floor, no shrinking finished seasons, sane values), then swaps `current` atomically. On any failure the last good version keeps being served and `state.json` records the error.
* Configuration:
  * `NBA_HOME_URL`: the "← Ravi Corrie" link, at runtime (and at build time via the `VITE_HOME_URL` build arg).
  * `NBA_REFRESH_HOUR_UTC`: the refresh time.
  * `NBA_REPORT_BASE`: an alternative report host, which is also useful to simulate failures.
  * `NBA_MIN_STINTS`: the validation floor.
* One-off commands:
  * `python -m nba_injury.refresh --once` runs a single pass.
  * `python -m nba_injury.refresh --rebuild` rebuilds from the cache without any network access.

Local development without Docker:

```bash
pip install -e ".[api,test]"
NBA_DATA_DIR=./data python -m nba_injury.refresh --once
NBA_DATA_DIR=./data uvicorn nba_injury.api.app:app --port 18100
cd web && npm ci && npm run dev       # proxies /api to :18100
```

## API

All responses are JSON. Groups are `all`, `body:<part>`, `sev:<diagnosis>` or `body:<part>+sev:<diagnosis>`, up to 8 per request. Seasons look like `2023-24`. Bad input returns 422. If the first collection hasn't finished, the API returns 503.

| Endpoint | Returns |
|---|---|
| `GET /api/health` | `status`, `data_ready`, `data_as_of` |
| `GET /api/meta` | data date, seasons with coverage, counts, sources, credit, method, refresh status, home URL |
| `GET /api/categories` | body parts and diagnoses with absence counts |
| `GET /api/curves?group=…&season=…` | KM step points with 95% CI, plus a summary per group |
| `GET /api/summary?dimension=body\|sev&season=…` or `?group=…` | n, events, median (CI), RMST ± SE, share still out at 7/14/30/60/90 days, season-ending % |
| `GET /api/compare?group=…&group=…&season=…` | pairwise log-rank (raw, Holm, BH) with plain-language sentences, plus a multivariate log-rank |
| `GET /api/results` | precomputed all-seasons body-part and diagnosis tests and the Cox model |

Interactive docs are at `/api/docs`.

## Tests

```bash
pytest                                # 104 tests, about 5 s
cd web && npm run build               # type-check and build the front end
```

* `test_statistics.py`: KM survival and at-risk counts, median, RMST beyond the last observation, and the RMST standard error, all hand-computed. Also the log-rank statistic against a hand calculation (and against the original's crude formula), Holm and BH, overlapping-group refusal, and the plain-language sentences.
* `test_stints.py`: returns, unknown-status games, exact season-end censoring, cutoff censoring, carried-in absences, trades, the 2020 hiatus, next-day previews, and the non-injury bucket.
* `test_classify.py`: 60 real reason strings.
* `test_parse.py`: both report layouts on synthetic word geometry, and the real PDFs if local copies exist in `tests/fixtures/local/` (gitignored, since the reports aren't redistributed).
* `test_api.py`: endpoints, validation, the 503 state, version reload, and a check that no per-player data appears in any response.
* `test_refresh.py`: a failed refresh keeps the last good version, an unreachable upstream fails the pass, shrink validation, the schedule, and atomic swap and prune.
* `e2e/smoke.mjs` (Playwright, against a running stack): the default view, hover and keyboard reading, URL state, season filter, the plain-language verdict, dark mode, a 400 px phone with reduced motion and touch, no console errors, and no horizontal scroll.

```bash
docker run --rm --network host -v "$PWD/e2e:/e2e:ro" -v "$PWD/shots:/shots" mcr.microsoft.com/playwright:v1.49.1-noble \
  sh -c "cd /tmp && npm i -s playwright@1.49.1 && node /e2e/smoke.mjs"
```

A failed refresh was also simulated on the live stack, once with an unreachable report host (`NBA_REPORT_BASE=https://invalid.example/`) and once with an impossible validation floor (`NBA_MIN_STINTS=999999`). Both times `current` stayed on the same version. The app kept serving it, and `/api/meta` reported `last_attempt_ok: false`, which the page shows in the footer.

## License

MIT for the code in this repository (see [LICENSE](LICENSE)). The NBA's injury reports are the NBA's and aren't included.
