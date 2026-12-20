<!-- Product changes and the reason for each release. -->
# Unreleased

- Removed the December 15 interrupted same-script history, the December 18 Anchor Automation Tasks pilot and the `supplements.json` export, so the report and dataset hold only the December 20 run.
- Replaced every result with a run of all six hosts on December 20, 2026 from one Google Cloud VM in us-central1, and removed the December 16 results, Oya’s separate reruns and Anchor Browser’s separate December 18 runs. Every row in a study now shares one day, runner and schedule. In Own agents and replay Oya passed 12 of 20 first runs and 11 of 12 replays, down from the 14 of 20 and 13 of 14 its separate rerun had shown. The methodology states where the runner sat and that Oya’s cloud is in the same region, and the setup guide describes how to start the same runner.
- Own agents and replay now says in its introduction that a model still reads the final answer after a replay. Shared agent explains why every host shows the same input token count. Concurrency no longer has a Plan column, which read “Undisclosed” for every host; the study’s limits still say account tiers are undisclosed.
- Replaced Oya’s rows in Same script, Controlled compatibility, Session persistence, File transfer, Idle resume and Concurrency with reruns of Oya alone on December 20, 2026 on v1.0.398. The other hosts keep their December 16 results, and each study states both dates. Shared agent is unchanged because its runner needs at least two hosts.
- Replaced Oya’s results in Own agents and replay with a rerun of Oya alone on December 20, 2026 on v1.0.398: 14 of 20 first runs and 13 of 14 replays, from 10 of 20 and 6 of 10. The other hosts were not run again and keep their December 16 results. The study introduction, the methodology, the dataset rows and the study article state both dates.
- Removed the caveat notice and the repeated ranking line from every study so the charts follow the introduction. The publisher disclosure and the shared study limits now appear once in the methodology, and the text exports and dataset keep each study’s caveat.
- Linked the report header and footer to the public GitHub repository so readers can inspect the benchmark code and data.
- Added a one-command local report, contribution and security guides, eight study articles and a reproducible CSV and JSON export.
- Restricted production deployments to pushes to the upstream main branch.
- Added canonical search metadata, a social card, structured study data, crawler rules, a sitemap, an RSS feed and two text exports of the benchmark catalogue.
- Notified IndexNow after successful production checks so search services can discover releases without affecting deployment health.
- Moved the social preview into the static asset bundle after the Worker returned HTTP 500 for the image route.
- Automated verified deployments from main through GitHub Actions. Each deployment checks the new build on both public hostnames and records the previous Worker versions for recovery.
- Locked the official Bun binary in both Linux jobs after the GitHub release download stalled.

## v1.0.1

- Routed www.browserwars.ai to the same Worker as browserwars.ai so both addresses serve the report over HTTPS.

## v1.0.0

- Configured the production website for browserwars.ai and kept the API accessible only through the website’s service binding.

- Moved both host comparison arrows inward to give them space from the border and the selected name.

- Removed the blue line before the study count so the text aligns with the report title.

- Ranked N+1 by the share of each host’s first-run passes that passed again with zero verified navigation model calls. Kept Anchor’s separate one-task experiment out of the comparison because it did not replay any of the nine original passes.

- Restored live updates and interactive comparisons on the local preview at `127.0.0.1`.

- Tested Anchor Automation Tasks on task 344. Published the failed session conversion and the successful recorded replay separately because the run did not report navigation model calls.

- Measured Anchor Browser’s own agent on the original WebArena tasks. Kept startup interruptions separate, verified the reported models and left replay unranked because Anchor does not report replay model calls.

- Explained Google’s model routing for the two agent studies, clarified the missing Anchor Browser results and removed long dashes from report text.

- Removed Workflow reuse from the public report and kept its measurements in the benchmark archive.

- Made all nine studies, interrupted runs, methodology and evidence readable in one continuous report. Added local provider marks and a section index that follows the reader without changing shared links.

- Ranked providers within each comparable metric card and made tied places visible so readers can distinguish equal results from missing measurements.

- Refreshed all nine studies, including 36 graded script attempts and one uninterrupted 20-task agent run. Tied each table to its collection date, distinguished warm Oya starts from Daytona fallback and documented the requested and reported Gemini versions.

- Wait for WebArena’s Docker initializer to finish before checking the dashboard. Record private readiness and relay timings so a cache rebuild can be distinguished from browser startup.

- Retained individual command durations in private script evidence to diagnose latency variation without changing the measured calls or public scores.

- Checked the new Oya cloud browser directly for its CDP ticket to avoid a separate fleet lookup during handover. The timing still includes fresh persona creation and the CDP connection.

- Reported per-study host coverage, separate concurrency observations and both interrupted script schedules. Added verified six-host shared-agent, workflow reuse and same-script results.
- Measured Oya persona, SDK and CDP startup times separately, removed a redundant native session lookup and counted chat calls during replay. Unconfirmed playbook deletion now stops native runs.

- Added Anchor Browser to host comparisons, marked studies it missed and showed completed infrastructure measurements with their methods and evidence.

- Grouped agent and infrastructure benchmarks, showed shared-agent and reuse diagnostics and ranked comparable results per metric so readers can see ties and missing data.
- Added five offline infrastructure plans and optional bounded cloud checks for compatibility, profile persistence, transfer integrity, idle response and concurrent startup.

- Added Anchor Browser as a sixth host in the baseline, reuse and same-script studies, with its per-session fee in the cost estimate. Its own generate-and-replay feature is not integrated yet, so the native replay study records it as not measured.

- Added a same-script study that runs one checked-in Playwright script on every host with no model, and splits startup into the time to hand over a browser and the time to load the first page.

- The hosted WebArena site can now be used from any machine. A trial-control service hands out one lease at a time over HTTPS and resets the site, so the benchmark runs from a fresh clone with provider keys and no Docker. Hosted results from here on form a new cohort.

- Added a separate WebArena repeat study for all five browser hosts, fresh-answer grading and dated browser-time and Gemini cost estimates. Retained failed, unsaved and unmatched trials for reproducibility.

- WebArena Verified now provisions an isolated shopping admin container for each live trial, with a private CDP relay and no manual site settings.

- Added a five-provider WebArena Verified runner with private dotenv configuration, a shared Gemini agent, official answer grading and offline report verification.

- Replaced the connectivity demo with BrowserWars so readers can inspect measured Oya context size separately from paired portal performance.
- Added Gemini token counting, randomized trial sheets and scoring checks to keep incomplete runs out of comparisons.
- Added 11 paired research leaderboards, versioned JSON plans, local scoring and protocol checks so differences in trial conditions cannot silently enter the same comparison.
- Measured original and trimmed synthetic form histories with Gemini and kept those counts separate from live task scores.
