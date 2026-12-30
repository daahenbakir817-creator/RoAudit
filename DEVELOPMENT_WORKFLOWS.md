# Development workflows

## Adding or changing a rule

1. **Research.** Find an official source for every Roblox claim. Check `RESEARCH.md` first.
2. **Acceptance.** Write down code that must be reported and code that must not, before writing the rule.
3. **Reference version.** Build the narrowest useful version.
4. **Port and compare.** Change the plugin too, then run `scripts/parity.py`.
5. **Test.** Positive, negative and edge cases. The examples in the rule text are tested too.
6. **Measure.** Run it on the pinned public projects and read the findings in their source. See [TEST_PLAN.md](TEST_PLAN.md).
7. **Independent review.** Someone who did not write it tries to break it with realistic code.
8. **Fix and register.** Every confirmed defect gets a row below and a regression test.
9. **Repeat** 5 and 6. Then update the docs and changelog.

A rule that stays noisy is narrowed, lowered to info or removed.

## Defect register

Tests are in `tests/test_regressions.py` as `test_d1...`.

| ID | Defect | Root cause | Correction | Prevention |
| --- | --- | --- | --- | --- |
| D1 | Rules found nothing in projects that use `:connect` | Only the modern spelling was listed | Accept the alias | Check a rule with zero hits against a search in real code |
| D2 | The action could run code from the scanned repository | `python -m` puts the working directory on the import path | Run with `-P` | Test tools from inside a hostile folder |
| D3 | Generated files of 60 KB took up to a minute | Helpers, blocks and strings were scanned again per use | Visit each once and remember results | Timed test with repeated and nested input |
| D4 | Create-once code reported as creation every frame | Only one guard form was known | General guard analysis that needs a value that is never nil | List common spellings of an idiom first |
| D5 | Data store calls reported although a caller uses `pcall` | Only one call level was followed | Follow local calls and functions passed on | Test chains, not single calls |
| D6 | Common unsafe remotes missed | Any use counted as a check, and few writes were known | Follow aliases, know writing methods, ignore bare presence tests | Start from known exploit shapes |
| D7 | Queues in fields missed, bounded history reported | Only plain variables, no look at the condition | Compare places, recognize a size limit | Include object-style code in tests |
| D8 | One extreme file ended the whole scan without a file name | Recursion outside the guarded parser | Iterative keys and a guard per file | Fault tests at every stage |
| D9 | Installed packages were scanned | Only two folder names were excluded | Add Wally and pesde folders | Review package managers per release |
| D10 | Unusual file names could forge or break CI output | Names were printed raw in some places | One escaping function | Hostile names in every format |
| D11 | `--force` could replace a handwritten file | Weak recognition of earlier reports | Match the complete summary line | Near-miss files in tests |
| D12 | Misleading advice for new objects and one-time listeners | The owner of the event was ignored | Skip fresh instances and guarded listeners | Ask who owns each object |
| D13 | Third copy of a nested function missed | Nested copies were dropped, not recorded | Record them as reference | Test three copies |
| D14 | Server file treated as client code | The innermost folder name decided | Outermost container decides | Test misleading folder names |
| D15 | Class methods and global handlers not followed | Only local functions were resolved | Resolve unique definitions per file | Cover beginner and object styles |
| D16 | `WaitForChild(name, 9e9)` reported as a risky timeout | Every numeric timeout was treated alike | Ignore timeouts of an hour or more | Read findings in real projects, not only counts |
| D17 | Listener on a new tween or animation reported as piling up | Only `Clone` and `Instance.new` counted as new objects | Know methods that create objects | Review findings in games, not only libraries |
| D18 | One-time effects reported as creation every frame | Conditions were ignored | Report only unconditional creation | Same |
| D19 | Sliding time windows reported as slow queues | Only size limits were recognized | Recognize a test on the first entry | Same |
| D20 | Listeners in Roact and React components missed | Only event handlers were followed | Treat component setup as repeating | List and read code the rule did not report |
| D21 | All imports of same-named scripts unresolved in place files | Ambiguity blocked absolute paths too | Block only relative paths | Test names that are common in Studio |
| D22 | `tonumber(value)` counted as a check on a client value | Every call counted as validation | Conversions pass the value on | Ask what a cheater can still send |
| D23 | Clean-up after `Disconnect()` and deeper caches reported as every frame | Only simple guards were followed | Follow both | Read every warning in real games |
| D24 | A hidden backdoor and four games that can wipe saved data gave no finding | The rules looked for tidy code, not for harm | New checks RA310, RA502 and RA503 | Ask developers what hurts them most |
| D25 | 98% of findings were suggestions | Everything was listed as equal | Problems first, suggestions on request | Judge the first screen, not the rule list |
| D26 | Two copied purchase handlers not reported in a place file | Copies were skipped entirely | Copies keep taking part in project checks | Test each project check with copies |
| D27 | Scripts in package folders skipped without a word | Only the plugin counted them | Say what was skipped | Never let less coverage look like a clean result |
| D28 | Thousands of scripts with one name took minutes | Unique names were searched from 1 each time | Remember the next number | Timed test with a realistic large game |
| D29 | Hostile place files caused tracebacks or large memory use | Trusted sizes, encodings and depth | Limits before allocation | Fuzz every reader |
| D30 | Copies named "Door 1.1" not recognized | The name was split on every dot | Compare the script kind only | Use names that people really choose |
| D31 | Printing or echoing a client value counted as a check | Joining text and `FireClient` were seen as validation | Treat them as neutral | Same as D22 |
| D32 | Data stores in globals not recognized | Only locals and fields were followed | Follow variables that only receive a store | Include beginner style |
| D33 | Listeners on remotes and doors inside `PlayerAdded` missed | Only events of the service itself counted | Follow fixed paths inside a service and spawned functions | Same |
| D34 | Throttled code reported as every frame | An early `return` was not seen as a condition | Recognize a time comparison | Test both ways to write a guard |
| D35 | Plugin and command line differed for copies, escapes and number notation | Parity ran only on folders | Parity also compares place files | Compare every mode |
| D36 | The plugin said "Nothing found" after reading nothing | An empty list was treated as a result | Separate messages for stopped, unreadable and empty | Same as D27 |
| D37 | Closing one page stopped the app for another | Pages were not told apart | Count open pages | Test with two pages |
| D38 | An unsigned program and a dropped file name with `&` are unsafe on Windows | Batch files and unsigned programs have limits | Only the signed Python starts, without arguments | Test on a PC with application control |

## Lessons

- A rule that finds nothing is not evidence of clean code.
- Passing tests written by the author of a rule prove little. The review found 15 more problems after 75 passing tests.
- Most false alarms came from guards, so test the guarded form of every pattern.


## Final integration review · 30 December 2026

- Browser checks still assumed the old fixture and ungrouped rows. Updated assertions for 14 visible groups, two quick wins, 17 groups including suggestions, 12 files and 16 rows on page two of the expanded fixture. Replayed five widths in Edge.
- The folder test compared a whole header to a filename even though project discovery adds a note. Assert the exact document title and the name portion of the header. The app suite passed.
- Rebuilt stale HTML with scripts/examples.py. Run its check and both browser suites whenever the fixture, grouping or controls change.
- Setuptools treated the assets directory as an undeclared package. Explicitly include the three runtime packages. Check an offline wheel install against the full suite and the stored examples.
