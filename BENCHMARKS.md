# Field validation · 0.1.0-rc.1

Measured on 29 December 2026 on a shared Windows 11 x64 computer with CPython 3.13.17. Each row is one scan in a fresh process with default settings and no Rojo project. Times exclude interpreter startup and report writing. Treat them as single observations, not a benchmark against other tools.

| Public project at pinned commit | License seen | Files | Lines | Seconds | Peak MiB | Findings |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| [Sleitnick/Knit](https://github.com/Sleitnick/Knit/tree/bb1ecf3dea69ca89147b9abe802a8c14399cb5e5) | MIT | 6 | 1,017 | 0.05 | 23 | none |
| [evaera/Cmdr](https://github.com/evaera/Cmdr/tree/ba4f0ffed0c3a0c90932f8e541cd362160bffd81) | MIT | 86 | 7,258 | 0.42 | 25 | RA103 × 1, RA302 × 5 |
| [matter-ecs/matter](https://github.com/matter-ecs/matter/tree/f31981ba5dbc481f637c08e9fa3765419d566501) | MIT | 68 | 8,643 | 0.50 | 26 | RA302 × 6 |
| [Epix-Incorporated/Adonis](https://github.com/Epix-Incorporated/Adonis/tree/a19a75724eb0046015fc95260c5cbd9869f4e6e5) | MIT | 194 | 72,437 | 4.74 | 42 | RA101 × 3, RA301 × 1, RA302 × 129, RA309 × 2, RA403 × 17 |
| [1ForeverHD/TopbarPlus](https://github.com/1ForeverHD/TopbarPlus/tree/664958f0c74b9932bf50a866f245ebdb25c61f1a) | MPL 2.0 plus credit notice | 19 | 5,378 | 0.34 | 25 | RA302 × 4 |
| [MadStudioRoblox/ProfileStore](https://github.com/MadStudioRoblox/ProfileStore/tree/45c9847cbcf1fc260369c50eb335aba7c35aecdd) | Apache 2.0 | 2 | 3,014 | 0.21 | 25 | RA103 × 2, RA301 × 2, RA302 × 7 |
| [Kampfkarren/zombie-strike](https://github.com/Kampfkarren/zombie-strike/tree/9a3497e49a02a15cc2875f96e85469308792ed9a) | MPL 2.0 | 500 | 45,605 | 3.23 | 28 | RA103 × 1, RA104 × 2, RA301 × 114, RA302 × 17, RA303 × 4, RA309 × 11, RA403 × 1 |
| [Sleitnick/RbxUtil](https://github.com/Sleitnick/RbxUtil/tree/5437776752daaeb2f6e43b23c03be2ee5af71a56) | MIT | 71 | 25,774 | 2.96 | 91 | none |

**Total:** 946 files, 169,126 lines, 12.5 seconds, 329 findings, no crashes and no rejected files.

As a parser check, the Luau scripts installed with Roblox Studio were scanned too: 7,645 of 7,646 files (about 1.03 million lines) were read without a syntax error. The other file exceeds the 2 MiB limit.

## Were the findings right?

RA301 and RA302 produced 285 of the 329 findings. The other 44 were compared with the source by one reviewer:

| Rule | Reviewed | Pattern present | Note |
| --- | ---: | ---: | --- |
| RA101 | 3 | 3 | Character scans every physics step |
| RA103 | 4 | 4 | Queues; usefulness depends on their length |
| RA104 | 2 | 2 | |
| RA303 | 4 | 4 | One is a real bug: a date occurs twice in a shop calendar, so one day's stock is lost |
| RA309 | 13 | 13 | |
| RA403 | 18 | 18 | Compared again as plain text |

Of the RA301 and RA302 findings, 52 were sampled before the latest changes and matched their description. Another 17 scheduler calls, in files that change their environment, were unclear; that case is now skipped.

**These numbers do not establish accuracy.** The rules were narrowed using the same projects: questionable findings from earlier runs led to rule changes. "Pattern present" does not mean the change is worth making.

## What was not shown

- RA102, RA201, RA202, RA304 to RA308, RA401, RA402 and RA501 found nothing in these eight projects. They rest on original tests and the example project. RA202 and RA304 each matched one location in Studio's bundled scripts, and both match the description.
- Missed problems were not counted systematically. An independent review found many, and [known limitations](KNOWN_LIMITATIONS.md) lists the remaining gaps.
- Time saved, bugs prevented and performance gains are unknown.

## Reproduce

Check out a pinned commit outside this repository and run `python scripts/benchmark.py PATH`. Add `--locations` for private review. No project code was executed or copied, and none of these projects endorses RoAudit.
