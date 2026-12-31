# Sync the records with the code

A unit is one decision of a record. Its link says where its code is (anchors) and which tests prove it (proofs), and states that the code does what the unit says today, all of it.

You judge; the `blueprint` command does the rest. It holds the form of a judgement, the words it takes and what each means; it gives the verdict, says what waits for the user, writes the links and makes the table of the report. Sync changes no code, no test and no unit's wording: those go to the user.

## 1. Get the form, the units and what changed

1. `blueprint sync schema` returns the form of a judgement and what each word in it means. Judge with those words.
2. `blueprint links check` lists the `stale` units, with their reasons and their baseline; the `moved` ones, whose code went to another file; the `planned` ones, never linked; and, in `system_unlinked`, those of a system record that were never linked. A place that changed has in `was` the lines it had at the baseline: read them there, and never link them as they are. Take the ones the user named; else the stale and the moved ones. Note now which of them are `verified`, as part 3 needs it and linking overwrites it: `links check` gives the state of a stale unit, `record show --links` that of any other. Past about eight, work in batches, a record at a time.
3. For each unit, read its text and its link: `blueprint record show <record> --unit D003 --unit D004 --links`. Read any contract, `CLAUDE.md` or doc that says the same thing: it is the quickest way to tell what was meant.

- **A linked unit that is neither stale nor moved**, named by the user or by a later part: judge it as a planned one, and don't trust its link. When it is `verified` and its link still holds every claim, leave it out: a tidier link is not worth the state.
- **A planned unit:** go to the code. When you doubt what was meant, read the commits that wrote the unit, from `git log -- <the unit's file>`.
- **A unit in `system_unlinked`:** judge it as a planned one, but only when the user named it or its record, or asked for all units. Most of these are rules for the components beneath, whose own units carry them out: leave such a unit unlinked, send no judgement of it, and count it for the report. Link one when code or text of the system's own carries it out, such as a hook or a file all components share.
- **A stale or a moved unit:** when a unit it cites was reworded, read that one as it is now. For its code, read the whole change since its baseline, not only the lines under its anchors, as what breaks a unit is often beside them. Start with the files its link names, then `git log --stat <baseline>..` for the rest. In a large change, save `git diff -M -C --color=always --color-moved=zebra --color-moved-ws=ignore-all-space <baseline>` to a file: it colours lines that only moved apart from lines that are new. Read every new line that bears on the unit. When one change made many units stale, read it once for all of them. For a moved one, see also what its old place holds now.

## 2. Judge each unit, claim by claim

Do this for a stale unit as for a planned one. Never just move the old ranges: the old link may have missed a claim, or pointed at another unit's code.

1. Split the title and the statement into claims: each thing that can be true or false by itself. "Only", "never", "every", "without" and a list that reads as complete are claims too. The why is not a claim.
2. For each claim, find the code that carries it out, and read it. Follow what happens, not a keyword, from the command the user runs to the end. For a "never" or an "only", look for the code that would break it, in callers and in what is called. A claim about what a reply says is carried by the text and by the refusal that sends it. Read the units that narrow this one, rejected ones too, in its record or named by a comment in the code: a claim that one of them contradicts differs, and a citation or a few words put it right.
   For a claim about everything of a kind, such as "every command", link the place they all go through and the test that goes through them all; else the few that differ, not each of them.
3. For each claim, find the test that would fail, or hang, if it stopped being true, and name to yourself the break it would catch. A test that only looks for a word in a file, or replaces the very code with a stand-in, proves nothing. One whose cases come from the list it should prove misses a value dropped from it. A claim with no such test has no proof: send none.
   One test seldom proves a claim. Go through the code that carries it: each condition, each value it names, each case. For each, think of the plain break, a slip someone who edits that line could make: it is left out or turned round, a value the claim names is another, a loop stops at the first. A condition made up to escape the tests is none. For one that catches the break, read all test names in each file you link, then search the others, also those of other commands that use the code, by function or message. Send each that catches a break the others miss, and no second one for one break.
4. When a claim differs, look for what says that it was meant. Silence says nothing. When two sources disagree, say so to the user.

**When the code is text**, such as a skill, a prompt or a rule that ships: what an agent does holds only when some text tells it so. The anchor is the whole line or lines that say the claim, or, for a claim about the order of a text and no other, its headings. Do not hunt for proofs of such text. A workflow or another file of settings is code: look for its tests.

**The places you send:**

- An anchor is the smallest run of whole statements that would have to change for the claim to change. It stands once in its file: when the same lines stand there twice, take in a line beside them. A proof is a whole test function, with its decorators.
- Send the source, not a copy made from it: the template, not the file it is written to. When the source is in another repository, send the copy here.

New wording says what was decided, never how the code does it, and changes as little as makes it true.

## 3. Send the judgement

Write the JSON, one or more units, to a temporary file, and run `blueprint sync judge --from /full/path/judgement.json`. The reply gives each unit its verdict, its impact and what happens next. Units in step are linked, unless the reply says that the user is asked first. For a unit that had a link, `gained` and `lost` name the places the new one adds and leaves out: look at each lost one again, and put it back when it still carries a claim, or catches a break no other proof does. One edited and linked again is in both, with no line numbers in `lost`, and needs nothing. `not_anchored` also names claims about an absence, which need none.

**A small decision this session changed itself.** When you changed a small decision and reworded its unit on your own judgement, along with the code, name the unit with `--own-change <record>:D003`, each time you send it. It is then linked without asking though a test of it was edited, and the reply and the table say that it was linked as your own change. Leave the flag out for a unit you did not reword, for wording that sync proposed, for a decision that is costly to change back or whose reason says that the user made it, and when you can't tell who changed it: the command can't see all of these. It refuses the flag, or leaves the unit waiting, where the files show that it does not fit, and says why: such a unit is the user's to decide, like any other.

Did what you read break a unit you were not asked about, or settle something that no unit records, such as a new rule? Name it to the user with its lines, and write no unit for it: only the user knows why it was decided.

**Then have the units verified that were so before.** When some of those you linked were `verified` before and are not any more, start the skill `blueprint:verify` with the names of those. For the others, start it only when the user asks: it costs far more than sync. It judges the links in a context of its own, without what you know of them: don't tell it what you think. Judge each unit in its `to_fix` again, with what it found, and send that. Do this once: what is still wrong after it goes in the report.

## 4. Look at the changed code no unit covers

Do this once the units are linked, for a pull request; for older code, only when the user asks. `blueprint coverage gaps --since <the branch it merges into>`, such as `origin/main`, lists the stretches the change added or edited that no unit covers; without `--since`, all there are. The code of a unit that is still stale is among them: pass over it. When it answers `not_allowed_now`, the repository has not said which files are its code: skip this part and say so in the report.

Read each stretch with the code around it, which may hold the decision though a unit is linked to it, and give it one of three answers, or each thing in it when it holds several.

1. **A unit already describes it.** `blueprint links show <file>` gives the units linked to the file; then look in the records of the parts it belongs to and of those above, `blueprint record show <record> --format text`. When the unit's link misses the lines that carry one of its claims, judge the unit as in part 2 and send it with them. When its link is whole without these lines, leave them.
2. **It is a decision no unit holds.** Someone chose this among ways that would also have worked, and changing it would matter to whoever uses or builds on it: what is refused, what is kept and where, a limit, an order, a default. Propose a unit to the user: its record, its kind, title, statement and why, and the lines. When a unit says almost this, propose new wording for that one instead. When it goes against a unit, say so. The reason is in a comment, the commit message or the issue; when none gives it, ask, and don't make one up. Write it only once they agree.
3. **Nothing was decided there.** An import, a helper, the plain way to do what a unit says. Most stretches are this. Count the stretches that hold nothing else in the report and leave them; never link them to raise the number.

## 5. Report

1. **What the user has to decide**, one item each, in the order of the reply's `to_decide`: a conflict, with what the unit says, what the code does and where, and both ways out; a unit to revise, with its new wording, and any rule or doc that still says the old thing; a unit not built, with what is missing; a unit in step that waits for their word, why, and what its link gains and loses; then the units you propose, ready to be written. A linked unit that was neither stale nor moved is listed nowhere once this report is gone: say so when it is untrue, and offer to file an issue for it.
2. **The table** of the reply. In a pull request, put it in the description. Name each unit linked as your own change, with its old wording and its new; the old one is in git, from before you reworded it.
3. **The claims with no proof**, from the verifier's report for the units it judged and from the reply for the others. Add each case of a claim you found no test for, as the reply names only a claim with no proof at all. Then any old link that was wrong. Say how many units you linked no verifier has judged. Say whether you ran the proofs. Run them only in an environment that is already set up. Never break code to test a proof, unless with `blueprint verify try`, which does it in a throwaway copy.
4. **How many stretches of uncovered code held no decision**, and how many units of a system you left unlinked as rules for its components.

## 6. Once the user decided

- They agree to a unit you proposed: `blueprint unit create <record> --kind D`, with its fields on standard input. Then judge it and send it.
- They agree to new wording: `blueprint unit revise <record> --unit D003`, with every field but `id`, on standard input. Then judge the unit again and send it, with `--approved`, as they have agreed. The units that cite it are stale now: run `links check` again, and judge those too.
- They agree to link a unit that waited: send the same judgement with `--approved <record>:D003`. One that was `verified` before then goes to the skill `blueprint:verify`, as in part 3.
- The code was wrong: once it is fixed, judge the unit again.
