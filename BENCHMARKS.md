# Field validation · 0.1.0-rc.1

30 December 2026 · Windows 11 x64, CPython 3.13.17. One default scan per fresh process with scripts/benchmark.py. Scan time excludes process startup and export. Peak working set includes the interpreter. Automatic project discovery was left enabled. Single observations under variable load.

**17 projects · 1,625 files · 299,747 lines · 332 findings · 44.9641 seconds summed.** No crashes or parser diagnostics. Luau and Python agreed on every compared finding and aggregate, including both Harbor inputs and 170 snippet findings. Agreement does not establish accuracy.

| Revision | License observed | Files | Lines | s | Peak MiB | Rule counts (omitted means zero) |
|---|---|---:|---:|---:|---:|---|
| [Epix-Incorporated/Adonis](https://github.com/Epix-Incorporated/Adonis/tree/a19a75724eb0046015fc95260c5cbd9869f4e6e5) | MIT | 194 | 72437 | 6.3528 | 46.8 | RA101 × 3, RA301 × 1, RA302 × 12, RA309 × 2, RA403 × 17, RA503 × 2 |
| [evaera/Cmdr](https://github.com/evaera/Cmdr/tree/ba4f0ffed0c3a0c90932f8e541cd362160bffd81) | MIT | 86 | 7258 | 0.8916 | 27.8 | RA103 × 1 |
| [Sleitnick/Knit](https://github.com/Sleitnick/Knit/tree/bb1ecf3dea69ca89147b9abe802a8c14399cb5e5) | MIT | 6 | 1017 | 0.0625 | 26.3 |  |
| [matter-ecs/matter](https://github.com/matter-ecs/matter/tree/f31981ba5dbc481f637c08e9fa3765419d566501) | MIT | 68 | 8643 | 0.6068 | 29.1 |  |
| [MadStudioRoblox/ProfileStore](https://github.com/MadStudioRoblox/ProfileStore/tree/45c9847cbcf1fc260369c50eb335aba7c35aecdd) | Apache 2.0 | 2 | 3014 | 0.1907 | 28.0 | RA103 × 2, RA301 × 2, RA302 × 1 |
| [1ForeverHD/TopbarPlus](https://github.com/1ForeverHD/TopbarPlus/tree/664958f0c74b9932bf50a866f245ebdb25c61f1a) | MPL 2.0 + credit notice | 19 | 5378 | 0.5989 | 28.8 | RA302 × 1 |
| [Kampfkarren/zombie-strike](https://github.com/Kampfkarren/zombie-strike/tree/9a3497e49a02a15cc2875f96e85469308792ed9a) | MPL 2.0 | 500 | 45605 | 5.3745 | 31.9 | RA104 × 2, RA202 × 3, RA301 × 114, RA302 × 1, RA303 × 4, RA309 × 11, RA403 × 1 |
| [chipioindustries/pounce](https://github.com/chipioindustries/pounce/tree/e95fb81bb64e085ebfe866c668e065c70ed14e08) | MPL 2.0 | 92 | 3299 | 0.7622 | 27.0 |  |
| [fern1ndosilva07-art/roblox-simulator-toolkit](https://github.com/fern1ndosilva07-art/roblox-simulator-toolkit/tree/c28a617f7a88c14976546b436804ec45e7882fec) | MIT | 11 | 655 | 0.1253 | 26.1 | RA310 × 1 |
| [itwillystyle/build-a-startup](https://github.com/itwillystyle/build-a-startup/tree/91b5ed63980dd2751b9ca1e54de7a19d4e0b6466) | licenses directory | 290 | 80628 | 18.1148 | 50.7 | RA101 × 2, RA202 × 1, RA302 × 55, RA403 × 2 |
| [JaxxonJargonGames/SoldiersVsZombies](https://github.com/JaxxonJargonGames/SoldiersVsZombies/tree/b01a4dab66d723b1615f8f95d21db85bfa86e9a1) | Unverified | 81 | 14490 | 2.0649 | 30.6 | RA101 × 2, RA104 × 2, RA301 × 32, RA302 × 3, RA309 × 8, RA310 × 2, RA403 × 31, RA502 × 3 |
| [matyasjay/campingsite](https://github.com/matyasjay/campingsite/tree/04f0583e54aaef95747edcaa8c720da71cfc88a5) | Unverified | 22 | 1399 | 0.1826 | 26.5 | RA104 × 2, RA307 × 1 |
| [mysterytwinshackhq7567-hub/hacker-tycoon-BASE](https://github.com/mysterytwinshackhq7567-hub/hacker-tycoon-BASE/tree/a9c50f426a1037ebf9b0b0572a73618a269f2382) | MIT | 47 | 11884 | 1.9136 | 30.4 | RA302 × 1, RA310 × 1, RA403 × 2 |
| [praga03/roblox](https://github.com/praga03/roblox/tree/0dc59d9b18afef3a217818ef70a8cb5a7f45fbe6) | Unverified | 27 | 5240 | 0.6288 | 28.7 |  |
| [RetakerMZ/roblox-simulator](https://github.com/RetakerMZ/roblox-simulator/tree/31a355dd0e8f6b8536dc71d85a65980987c1b9ce) | Unverified | 12 | 668 | 0.2899 | 26.9 | RA310 × 1 |
| [Writtentoast599/Build-a-Zoo-Steal-A-Creature-](https://github.com/Writtentoast599/Build-a-Zoo-Steal-A-Creature-/tree/7c2328dd2663f83f02a3485eff4255f8452b8ee6) | Unverified | 97 | 12358 | 2.0159 | 29.3 |  |
| [Sleitnick/RbxUtil](https://github.com/Sleitnick/RbxUtil/tree/5437776752daaeb2f6e43b23c03be2ee5af71a56) | MIT | 71 | 25774 | 4.7883 | 98.5 |  |

Public snapshots were inspected as data only. Unverified means no clear top-level license was confirmed. No reuse rights are assumed. No public project source or reports are distributed. These projects do not endorse RoAudit.

## Earlier manual review (historical subset of eight projects)

The following notes predate the final rule changes. They describe the earlier sample only. No new precision claim follows from the expanded benchmark.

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


## Large synthetic places

The extracted CPython 3.14.11 Windows runtime scanned three generated variants of a 600-script, 98,400-line fixture. Each was read once before timing a full scan, in a separate process. No parse errors. These measurements are separate from the public corpus.

| Input | Size in decimal MB | Read seconds | Scan seconds | Peak MiB |
| --- | ---: | ---: | ---: | ---: |
| Binary RBXL | 5.48 | 0.6 | 9.3 | 80 |
| XML RBXLX | 32.20 | 2.5 | 10.1 | 58 |
| Second binary RBXL | 5.46 | 0.5 | 9.8 | 80 |
