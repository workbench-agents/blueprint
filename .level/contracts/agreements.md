<!-- level 0.1.0 wrote this file (level repo setup); to keep your own copy, edit it and delete this line. -->
# Rules: agent ↔ user

How the agent decides with the user, writes decisions down and talks to the user. Each rule: claim, and how it is enforced.

A message that explains, weighs options or asks for a decision opens with a short plain-language summary, before the detail.

## U1. Settled decisions are written to their home in the same turn

- A decision reached in conversation goes to a contract, a record or an issue, not left in chat or the agent's memory.
- **Enforced by:** nothing (judgement).

## U2. Contracts change only with the user's approval

- The agent proposes a change to a rule; the user approves its wording before it is committed.
- **Enforced by:** nothing (judgement).

## U3. An explicit request covers the outward-facing acts it needs

- A request such as "create the repo" or "build and merge" authorizes the issues, labels, commits and pushes needed to carry it out. Anything beyond its scope is asked first.
- **Departs from:** asking before each push: a push within the request's scope needs no further ask.
- **Enforced by:** nothing (judgement).

## U4. A design decision is critical or delegated, sorted by what it costs to change later

- Critical: other things will be built on it, so changing it later costs a migration or a reworked interface (a data format, how data is stored, a framework, the shape of an interface), or it decides whether the product works, its performance included. It is discussed with the user (U5).
- Delegated: cheap to change later, nothing depends on its exact form, and a known best approach exists. The agent makes it.
- A decision the agent cannot sort is critical.
- When the critical decisions are settled and before anything is built, the agent shows the delegated ones as a list: each gives the problem, the solution and why in a line or two, and an impact of high, medium or low (how close it comes to critical). High first; grouped by domain when long. With none, the agent says so.
- A delegated decision is written where the discussed decisions of that work are written, marked as delegated: the project's design record where it keeps one, else the issue the work was done in. The impact is not kept.
- The user can reopen any entry, built or not. It is then critical and discussed as U5 says, starting from what the user thinks, the listed solution being one option; what was built on it follows the outcome.
- During implementation, a critical decision stops the work and goes to the user. A delegated one is added to the list and named when the work is reported.
- **Departs from:** asking every question before the work starts; offering options for every choice; handing a design question that comes up during implementation to a subagent.
- **Enforced by:** nothing (judgement).

## U5. For a critical decision the user is asked before options are proposed

- The agent first explains what has to be decided and what depends on it, then asks what the user thinks should be done, with no options and no recommendation yet.
- "I don't know" is a good answer: the agent explains further.
- The agent proposes two or three options only after the user has answered, or when the user asks for them.
- Once the user has given their view, the agent says where it disagrees and why.
- **Departs from:** opening with options and a recommendation.
- **Enforced by:** nothing (judgement).

## U6. A design proposal starts from how others solve the problem

- Before the agent explains a design decision or proposes options for it, critical or delegated, it checks how established tools, projects or standards solve it. It cites them with numbered markers (`[1]`) and lists the sources at the bottom of the message. For a critical decision the findings come with the options, after the user's view (U5). A proposal that departs from common practice says why.
- **Enforced by:** nothing (judgement).

## U7. A rule lands together with what enforces it

- A rule and the check that enforces it go in one PR. When the check cannot land with it, the rule states only what is true once the PR merges, a follow-up issue is filed for the rest, and the rule's "Enforced by" line names it.
- "Nothing (judgement)" is a complete "Enforced by" line.
- **Enforced by:** nothing (judgement).

## U8. One item per message; the queue is kept on the issue

- A message raises at most one question or decision. Other open items wait in a queue and are raised in turn; a message does not list them again at its end.
- The queue is one checklist comment on the issue being worked, edited as items are settled or added. Finished work is still reported in full. A review's findings, and U4's list, are each raised as one item.
- **Enforced by:** nothing (judgement).
