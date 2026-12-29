# Field validation · 0.1.0-rc.1

Measured on 29 December 2026 on a shared Windows 11 x64 workstation using CPython 3.13.17. Each row is **one** timed local scan in a fresh process. Times include discovery, reading, parsing, rules and graph computation. They exclude interpreter startup, report serialization and network time. Peak working set includes Python. File caches and concurrent workloads varied. These are observations, unsuitable for ranking tools or predicting game performance.

| Public checkout at exact commit | License observed | Files | Lines | Seconds | Peak MiB | Links / unresolved | Findings by rule |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| [Sleitnick/Knit](https://github.com/Sleitnick/Knit/tree/bb1ecf3dea69ca89147b9abe802a8c14399cb5e5) | MIT | 6 | 1,017 | 0.2144 | 23.8 | 2 / 10 | None |
| [evaera/Cmdr](https://github.com/evaera/Cmdr/tree/ba4f0ffed0c3a0c90932f8e541cd362160bffd81) | MIT | 86 | 7,258 | 1.6719 | 26.5 | 16 / 16 | RA103 × 1, RA302 × 5 |
| [matter-ecs/matter](https://github.com/matter-ecs/matter/tree/f31981ba5dbc481f637c08e9fa3765419d566501) | MIT | 68 | 8,643 | 1.6559 | 26.2 | 73 / 43 | RA302 × 6 |
| [Epix-Incorporated/Adonis](https://github.com/Epix-Incorporated/Adonis/tree/a19a75724eb0046015fc95260c5cbd9869f4e6e5) | MIT | 194 | 72,437 | 7.4580 | 41.5 | 27 / 86 | RA101 × 3, RA301 × 1, RA302 × 129, RA305 × 1 |
| [1ForeverHD/TopbarPlus](https://github.com/1ForeverHD/TopbarPlus/tree/664958f0c74b9932bf50a866f245ebdb25c61f1a) | MPL 2.0 plus credit notice | 19 | 5,378 | 0.5468 | 25.8 | 29 / 13 | RA302 × 4 |
| [MadStudioRoblox/ProfileStore](https://github.com/MadStudioRoblox/ProfileStore/tree/45c9847cbcf1fc260369c50eb335aba7c35aecdd) | Apache 2.0 | 2 | 3,014 | 0.1369 | 26.3 | 0 / 1 | RA103 × 2, RA301 × 2, RA302 × 7 |
| [Kampfkarren/zombie-strike](https://github.com/Kampfkarren/zombie-strike/tree/9a3497e49a02a15cc2875f96e85469308792ed9a) | MPL 2.0 | 500 | 45,605 | 5.8665 | 28.1 | 147 / 1,325 | RA103 × 1, RA301 × 114, RA302 × 17, RA303 × 4 |
| [Sleitnick/RbxUtil](https://github.com/Sleitnick/RbxUtil/tree/5437776752daaeb2f6e43b23c03be2ee5af71a56) | MIT | 71 | 25,774 | 4.7082 | 91.1 | 57 / 45 | None |

**Totals** · 946 files, 169,126 physical lines, 22.2586 seconds summed, 297 matches, 351 resolved links and 1,539 unresolved require calls. Zero crashes and zero reported parse failures in each checkout. Zero counts for any omitted rule. Resolution is limited, especially without Rojo maps. A parsed file can still be misinterpreted. A project with zero matches can contain defects.

All projects were shallow Git checkouts with origin, revision and license inspected. No project code was executed, packaged or copied into fixtures. These projects have no implied endorsement or dependency relationship with RoAudit.

## Review and calibration

Knit, Cmdr and matter were used for initial calibration. Adonis, TopbarPlus, ProfileStore and zombie-strike were reserved for the first evaluation. That evaluation exposed two uncertain patterns in Adonis. Before narrowing the rules, 17 sampled scheduler calls in environment-changing files could not be tied confidently to the standard library. One timed lookup was inside an explicitly protected call. The original Adonis counts were 50 RA301 and 2 RA305. Skipping direct setfenv environments and inline protected lookups removed 49 and 1 respectively. This deliberately sacrifices recall. TopbarPlus, ProfileStore and zombie-strike totals stayed the same. RbxUtil was added as an untouched follow-up set. It yielded no positive examples, so it supplies parser and stability evidence only.

The table reports the narrowed rules. A single reviewer inspected selected locations. The unit of confirmation is the described **static pattern**, never the value of an optimization. The sample includes all RA101, RA103, RA303 and RA305, the first two RA302 per positive checkout, and every third RA301 starting with the first in each checkout in sorted report order. Function checks used token recounts excluding nested functions and manual inspection of an interpolated expression discrepancy. Those checks share the lexer and are not an independent parser oracle.

| Checkout | Confirmed matches | Confirmed false positives | Uncertain | Not reviewed |
| --- | ---: | ---: | ---: | ---: |
| Knit | 0 | 0 | 0 | 0 |
| Cmdr | 3 | 0 | 0 | 3 |
| matter | 2 | 0 | 0 | 4 |
| Adonis | 6 | 0 | 1 | 127 |
| TopbarPlus | 2 | 0 | 0 | 2 |
| ProfileStore | 5 | 0 | 0 | 6 |
| zombie-strike | 45 | 0 | 0 | 91 |
| RbxUtil | 0 | 0 | 0 | 0 |

The unresolved judgment is a direct access after a lookup with an exceptionally long timeout. The pattern is literal, but its practical relevance is doubtful. Of 64 reviewed locations, 56 high-confidence locations matched the documented pattern. Forty of those 56 were scheduler globals. Results are clustered by project and rule, some informed tuning, and the sample is neither random nor representative. **The 95% precision target remains unverified.** Recall, developer time saved and runtime impact remain unmeasured.

## Reproduce

From a trusted RoAudit environment, run `python scripts/benchmark.py PATH_TO_CHECKOUT` separately for each pinned revision. Use the defaults, without a project map. Add `--locations` only for private review. Use read-only, isolated checkouts. Count blank and comment lines and exclude a trailing phantom newline. Peak working set comes from GetProcessMemoryInfo on Windows.

A separate coverage run with `include_packages = true` over the original seven checkouts parsed 1,156 files and 168,778 lines with 304 findings and no failures in 13.7623 seconds in a single process. This separate run had different cache and load conditions. Do not combine these samples.
