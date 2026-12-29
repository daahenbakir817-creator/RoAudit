# Pilot and launch playbook

For maintainers. These are plans and unpublished drafts. A release approval covers only the approved release. Obtain separate permission for outreach. Read each community's current rules before posting and skip any venue where the post does not fit.

## What we want to learn

Will someone who already uses a Luau editor or linter run a second check before merging a change? The [research](../RESEARCH.md) suggests a specific test. Let reviewers start from yesterday's scan, find a new callback risk and decide what to profile. A useful outcome can also be recognizing a harmless pattern and moving on.

## First 30 days

| Window | Owner and action | Checkpoint |
| --- | --- | --- |
| Days 1–3 | Release maintainer verifies the package in a clean environment, runs the example in the README and compares two reports. Review names, license, privacy, accessibility and artifact contents. | Block the pilot for source disclosure, unrequested writes, crashes, misleading clean scans or broken installation. Verify private reporting before sharing a public link. |
| Days 4–7 | After approval, open one opt-in discussion for a small pilot. Aim for two newcomers, two frequent Rojo users and two CI maintainers. Include at least one keyboard-only review and several operating systems. | Record voluntary participation by workflow only. If a group is absent, mark it untested. |
| Days 8–14 | Ask each participant to try the example, compare two revisions and challenge one recommendation. Run the same tasks on a second project only if the participant has permission. | Review every blocker and false alarm. Prefer narrowing one noisy rule over adding a new one. Publish a concise changelog for the next candidate. |
| Days 15–21 | Offer one optional follow-up in the same thread. Ask what prompted a second scan or why they stopped. Repeat failed tasks with the corrected build. | Show the number who responded and the denominator. Separate observed return use from stated intent and nonresponses. |
| Days 22–26 | Documentation maintainer records the example below. Add captions, transcript, installation notes and a real screenshot. Recheck the published package from a fresh directory if available. | Every command must match the released version. Use the actual report and disclose what the scanner cannot infer. |
| Days 27–30 | With explicit permission, share one relevant tutorial or announcement in an appropriate community. Summarize pilot results with limitations and the next three decisions. | If installation or trust still blocks repeat use, extend the pilot. Never treat a deadline as evidence of readiness. |

### Pilot worksheet

Use an original copy of the bundled example and the same scan scope for every run. Tell participants that public replies are visible. Ask for no names, contact details, full reports, project archives, private paths or credentials. Keep only the feedback they choose to submit. There is no background usage tracking.

1. From a clean directory, install the candidate and run the README example unaided. Time from starting setup to a readable report. The onboarding target is five minutes. Record the first point of confusion, environment and any setup already present.
2. Save the scan as JSON. In a disposable copy add a file named `Queue.luau` containing the example below. Scan again using the saved baseline. Ask the participant to locate the new item and explain when the warning would matter.
3. Replace the loop with the second version. Scan against the previous result. Ask what was resolved and why the data cannot establish a frame-time change. Repeat with a malformed file and check whether incomplete coverage is clear.
4. Ask how they would investigate an expensive callback with Script Profiler. For a timed comparison, use separate equivalent changes, reverse the method order for alternate participants and compare to their usual tools. Record wrong answers as well as time.
5. Invite an optional follow-up seven days later. Ask which task prompted another scan, which warning was ignored and what would make them remove the tool.

```luau
local jobs = { "A", "B", "C" }
while #jobs > 0 do
    print(table.remove(jobs, 1))
end
```

For this fixed batch, preserve print order and empty the table after iteration.

```luau
local jobs = { "A", "B", "C" }
for _, job in ipairs(jobs) do
    print(job)
end
table.clear(jobs)
```

The example is intentionally tiny. It teaches how repeated front removals shift later elements. A three-item queue may be entirely acceptable. A live queue that changes during processing needs different handling.

| Record per voluntary response | Report back to the community |
| --- | --- |
| Version, broad workflow, OS, prior setup, elapsed time, task success, blocker | Counts per task and workflow, individual times or range, and missing environments |
| Rule ID, expected behavior, observed location, action taken, uncertainty | Reviewed counts for confirmed matches, false alarms, uncertain examples and misses |
| Repeat task or reason for dropping the tool | Returned, declined, did not answer and unknown, each with a denominator |

These are pilot observations from volunteers. Avoid projecting them to all Roblox developers. A clean run on synthetic code cannot establish precision on real projects.

## Feedback and prioritization

Use [issue templates](../.github/ISSUE_TEMPLATE/) for reproducible bugs, finding disputes and requests. Route sensitive problems to [private reporting](../SECURITY.md). Once a week, group duplicates by the task, preserve distinct counterexamples and reply with a short decision in the approved project channel.

- **First priority** goes to unintended writes, privacy, hangs, misleading success and install failures. Pause distribution for an unresolved release blocker.
- **Next** reproduce incorrect findings with original fixtures. Track clearly wrong, uncertain and confirmed cases separately. Recheck an independent example before widening a rule.
- **Then** compare feature requests by recurring impact, distinct workflows affected, availability of a workaround, maintenance cost and risk of added noise. Two independent reproductions make a good candidate for a small trial. One serious accessibility problem is enough to act.
- **Close the loop** by recording the decision, rationale, acceptance test and outcome. Defer requests without a clear review action. Revisit deferred ideas monthly. Reactions and stars cannot substitute for a concrete example.

For days 31–60, focus on the two most common adoption blockers and repeat the failing tasks. For days 61–90, compare retention across workflows, reassess parser coverage and decide whether editor integration would remove more friction than better CI output.

## 60-second demonstration script

Record the actual release in a clean account with neutral directory names. Show commands from the tested README and real output. Keep cuts obvious and caption all speech.

| Time | Picture | Narration |
| --- | --- | --- |
| 0–10 s | Show the original example and save its first scan as JSON. | “Our project already has warnings. I want to see what this change adds.” |
| 10–22 s | Add the queue example. Run the baseline comparison and open the HTML report. | “RoAudit reads Luau files locally. I saved the earlier findings so I can focus on the new ones.” |
| 22–36 s | Filter to new findings, open RA103 and point to the file and line. | “Removing the first element shifts the rest. With three items I might leave it alone. A large batch deserves a look.” |
| 36–49 s | Show the fixed-batch edit and compare with the second scan. | “Here the batch is fixed. I can visit each item in order, then clear the table. The original warning disappears.” |
| 49–60 s | Show the comparison, coverage and rule limitations. | “That tells me the pattern is gone. To find out whether frame time changed, I'd measure the same scene in Roblox.” |

## Tutorial ideas

- **Adopt a scanner halfway through a game.** Start with a baseline, add one finding, move its line, then exclude a file. Explain the difference between unchanged, resolved and unverified.
- **When a connection deserves a second look.** Compare a one-time listener with a new listener inside a frame callback. Draw the owner lifetime, inspect teardown and check a repeated play session.
- **Follow a require cycle.** Trace two eager imports and a deferred import. Move shared definitions to a third module, rescan, then test initialization in Studio.
- **Read a static warning alongside Script Profiler.** Choose one candidate, capture equivalent sessions on the same device, report variability and keep a change only if it preserves behavior and helps the measured workload.

## Drafts for approved distribution

Attach the verified release link and a screenshot of the shipped example when posting. Adapt to the target venue and disclose maintainer affiliation. Publish only where allowed. Avoid repeated posts or requests for engagement.

### Roblox Developer Forum · Community Resources

**RoAudit for Luau — review new findings between two local scans**

I maintain RoAudit, a free, open-source CLI for Roblox projects stored as Lua or Luau files. We designed it for a familiar review problem. When a project has dozens of accepted warnings, how do you find the one introduced by today's change?

Save the first scan as JSON, edit a copy of the example and compare again. The offline HTML report gives file locations, explanations and examples. One check catches a listener connected inside a frame callback when its handle is discarded. Whether that listener actually survives depends on the owner.

The scanner reads local files. It cannot inspect a running game or predict FPS. Keep Script Analysis and your profiler in the workflow. The README includes installation, a sample project and coverage limits.

I'd like to hear about one warning where the advice would be wrong. A tiny invented example and rule ID are enough. Please keep private game files and reports out of replies.

### Reddit · Roblox development community

**How do you keep old Luau warnings out of a code review?**

I maintain a free local tool called RoAudit. My favorite test is to save a scan, add a queue that repeatedly removes item one, and compare. You can see the new warning without sorting through the old ones. For a tiny queue, ignoring it may be the right call.

It's for projects with files on disk. Use Python or the portable Windows build. It cannot measure game performance. There's a small example and a report in the repository. If you already use Selene or luau-lsp, which part of this review would still cost you time? Please use fictional examples.

### GitHub Discussions · Welcome

**Which finding changed what you did next?**

Start with the README example. Save one scan, make a small edit and compare. Tell us which location you checked first, what action you took and what the explanation missed. If you stopped during setup, the step that blocked you is useful too.

Use Issues for reproducible bugs and the private security channel for sensitive reports. A version, rule ID and tiny original fixture are enough. Please keep personal data, game files and full reports private.
