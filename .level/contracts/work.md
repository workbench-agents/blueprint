<!-- level 0.1.0 wrote this file (level repo setup); to keep your own copy, edit it and delete this line. -->
# Rules: working an issue

How the agent works an issue through to a merged PR, and the conventions of the code it writes. Each rule: claim, and how it is enforced.

## I1. An issue is a frozen snapshot of the ask

- It says what is wanted and how to tell it is done. Intent, constraints, decisions and rejected approaches belong in the design record; the issue links to it.
- The ask is edited only when the user agrees that an addition stays in the issue (W5).
- **Enforced by:** nothing (judgement).

## W1. An issue is discussed and implemented in one session

- One session holds an issue's design and implementation; the implementation is not handed to a subagent or another model. Reviews still go to a reviewer agent (W2).
- A session may go on to the next issue, such as a related sub-issue. When the next is unrelated or the session is long, the agent suggests `/clear` or `/compact` between issues, once one is finished, and the user decides.
- **Departs from:** planning on one model and implementing on another, in a fresh context or a subagent: one session does both, on the model the user picked.
- **Enforced by:** nothing (judgement).

## W2. Every PR is reviewed by a reviewer agent before it goes to the user

- Before a PR is handed to the user, a reviewer agent with a fresh context reviews it; once its findings are discussed and the agreed fixes pushed, the PR goes to the user. Until then it cannot merge: a draft, where the host has drafts.
- A PR that Dependabot opens is the exception: its checks are its review.
- When the reviewer reports, the agent checks each finding against the code and brings the findings to the user, marked confirmed, overturned or unverified, each with the action it proposes. It changes nothing until they are discussed.
- **Departs from:** fixing a review finding as soon as it is checked against the code.
- **Enforced by:** nothing (judgement).

## W3. A PR that changes after its review is graded before another review

- A push that holds only fixes the user approved in a findings discussion, a merge of `main` without conflicts, or a reopen with no new commits needs no new review. Any other change, the user's requests and a conflict's resolution included, does.
- Then the agent lists what changed, marks each change critical, or with an impact of high, medium or low, by what a defect in it would cost, recommends another review if any is critical or high, and asks the user whether to run it.
- **Enforced by:** nothing (judgement).

## E6. A pushed branch takes `main` by merging, not rebasing

- Until a branch's first commits are pushed, it may be rebased onto `main`. Once they are pushed, `main` is brought in with `git fetch origin` and `git merge origin/main`, and the branch is never force-pushed. Dependabot's branches are its own: it rebases and force-pushes them, and no one else pushes to them except to fix them.
- **Enforced by:** nothing (judgement).

## W4. Work that outgrows its issue is split into sub-issues, one PR each

- A split issue stays open as the parent. Each piece is a sub-issue of it, in the order the pieces are built, worked like any issue: its own branch, PR and review. All the sub-issues are filed at the split, before the first is started.
- At the plan: when it lists more than three topics, or would add more than about 500 lines (tests included, lock files not), the agent proposes the split before anything is built.
- Before a PR is opened: when the work passes either mark, or its parts do not hang together, the agent asks the user whether to split it; a large change simple to review, such as a rename, may stay whole. Below the marks, it states the size and the topics when it reports the PR.
- Work already on the parent's branch is carried into the sub-issues by content: each starts from `main`, the agent copies its part over and writes new commits. The parent's commits are not kept, and no PR is opened from its branch.
- **Enforced by:** nothing (judgement).

## W5. An ask that grows during design is placed with the user

- When a decision adds something the issue's test of done does not cover, the agent says so in the message that settles it, and proposes where it goes: a separate issue, when the ask is complete without it; sub-issues, when it belongs to the ask and the whole passes W4's marks; or the same issue, whose test of done the agent then edits. The user decides, and the agent files what was agreed (U3).
- **Enforced by:** nothing (judgement).

## W6. A finding is fixed, not silenced

- A finding of the repo's checks is fixed. A deliberate exception is marked on its line with the rule and a reason, such as `# noqa: <RULE> - <reason>`.
- **Enforced by:** nothing (judgement).

## C7. A time is ISO-8601, to the second, with its zone; English is the only language

- A time the code writes, stores or compares is ISO-8601, to the second, in UTC (`2026-12-04T09:13:51Z`). A time read in another form is converted to it first, never compared as text.
- The code sets the form itself: a tool whose output depends on the locale or the time zone runs under `LC_ALL=C` and `TZ=UTC`.
- English is the only language supported. That is an assumption, and it is not tested.
- **Enforced by:** nothing (judgement).
