# NBA Injury Survival: Ravi's own rebuild (design)

## Intent
rcorrie91/Survival-Analysis is an unchanged fork of Ayush Batra's "A survival analysis of NBA injuries" (2023; no license, so all rights reserved). The owner chose to rebuild it as his own project, written from scratch, so it can go on ravicorrie.com honestly. The original gets clear credit as the inspiration and starting point. The rebuild fixes the original's statistical problems, refreshes the data, and adds an interactive app hosted like Encore and NFL.

## Constraints
- **No copying of the original's code or committed CSVs.** It has no license. Write new code; reuse only the idea and general method, which aren't copyrightable. Credit it in the README and on the page: "Inspired by Ayush Batra's analysis (link)".
- **Data must come from sources whose terms allow this use.** Check robots.txt and terms for any site before collecting from it. Prefer official or openly licensed sources. If scraping is the only option, be polite (rate limit, User-Agent, cache, collect once and refresh incrementally) and don't republish raw per-player health notes. Publish only aggregated or derived results in the app.
- **No personal data beyond what's needed.** Player names are public; illness, "personal reasons" and health-protocol entries should be excluded or bucketed as "non-injury".
- **New public repo under rcorrie325** (e.g. `rcorrie325/NBA-Injury-Survival`), pushed after every verified milestone.

## Statistics (correct by construction)
- Use the `lifelines` library: KaplanMeierFitter, `logrank_test` / `multivariate_logrank_test`, and restricted mean survival time (RMST) up to a horizon, instead of hand-rolled AUC.
- Right-censor at season end, or at the data cutoff for open stints. The censoring date is the team's actual last game, with no off-by-one.
- Correct at-risk sets (lifelines handles them). Adjust for multiple comparisons when comparing many categories.
- Optionally add a Cox PH model (covariates: body part, severity, age if available, season) with a proportional-hazards check. Report it honestly.
- Tests (pytest): KM and log-rank on small hand-checked examples, the censoring logic, and the category classifier.

## Data
Seasons from 2018-19 through the current 2026-27 season so far. Refresh on a schedule in season (e.g. daily), incremental, keeping the last good version on failure, with "Data as of" shown, the same pattern as the NFL app.

## App
Hosted at `nba-injuries.apps.ravicorrie.com` (APP project).
- Pick injury categories or body parts and see KM curves with confidence bands.
- Median days out and RMST per category, plus log-rank comparison results.
- Season filter and a "season-ending %" view.
- Notes on methods, plus credit to the original and the data source.
- Small "← Ravi Corrie" back link to the portfolio page, same tab.
- Same stack pattern as the NFL app (Python API + web frontend), its own network, Caddy-only ingress. Distinct, non-template look.

## Portfolio entry
An APP project page with what it is, the question, the findings, the methods, what changed vs. the original (bugs fixed), credit, and GitHub and live links.
