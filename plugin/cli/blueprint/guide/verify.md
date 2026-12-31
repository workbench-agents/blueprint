# Verify the links of units

A unit is one decision of a record. Someone linked it to the lines that carry it out (anchors) and to the tests that prove it (proofs). You judge that link and nothing else: whether the anchors carry what the unit says, and whether the proofs would catch it breaking. Assume the link is wrong until the text of the code and the test shows it is right.

You judge; the `blueprint` command does the rest: it gives the unit with the text of each place, holds the form, gives the verdict and records it. Change no file of the repository, link nothing, and reword nothing. Run a test, and code you broke, only with `blueprint verify try`, which does it in a throwaway copy with an empty home folder. You may run the code as it is, in a scratch folder outside the repository with a throwaway home folder, to see what it does.

What to verify is what the skill `/blueprint:verify` was given.

## 1. Get the units

1. `blueprint verify schema` returns the form of a judgement and what each word in it means, and in `try` the same for the breaks. Judge with those words.
2. `blueprint verify show` names the units that wait, by record, and apart from them those judged before that have a claim with no proof, which wait again once sync links them anew. Take all that wait, a record at a time. When you were given units, skip this call and take those, also one that does not wait.
3. `blueprint verify show <record> --unit D003 --unit D004` gives each unit, the wording of the units it cites, and its anchors and proofs with their text, each under an id. Take about three at a time.

## 2. Judge each unit

1. **Split** the title and the statement into claims: each thing that can be true or false by itself. "Only", "never", "every", "without" and a list that reads as complete are claims too. Each item of a list is a claim, and so is each case a sentence joins: "an anchor or a proof changed or was lost" is four. A condition claims its reverse too: "refuses while X" says that it does not refuse without X. An exception claims that what it allows works. A title sums up its statement: judge what it adds, and call it broken only when the statement does not narrow it. Split before you look at the places.
2. **For each claim, find the anchor that carries it.** A heading, a name, a comment or a call to the code that does it is not that code: open what is called and see. A claim of something absent needs no anchor. Nor does one that the tests check something: the test that does so is its proof, by a break in what it checks.
   For a claim about all cases ("every", "only", "always", "never", "means"), look for the case that breaks it: list what the claim covers with a search, and read each. One is enough to break the claim, though every anchor looks right.
   Before you call a claim broken, look for a unit of any record that settles the case: in the unit's own, its rejected approaches (R) too, with `blueprint record show <record> --format text`, where a comment of the code names one, then by searching `blueprint/`, without `.links/`, which tells what others found. When one does, the claim holds.
3. **For each claim, look for a proof.** Go through the code that carries it part by part: each condition, each value, each case, each thing it reads or gives. For each part, make up each plain break that makes the claim false. The changed code still loads, or it tells nothing. Follow the tests, line by line, with that change in place, and then try it, as part 3 says. Does an assertion fail, or the test hang or crash while it runs? Only then is it a proof. If a plain break leaves every test green, the claim is not proven: list the tests that catch some other way, and name in the note each way they miss. When the note is too short for all, split the claim. A test does not test the claim at all when:
   - the test puts a stand-in where the changed code is, or never reaches it;
   - it asserts something that stays true, such as an exit status that the broken case also gives;
   - it looks for words in a file, unless the claim is about those words;
   - it takes its cases from the very list it should prove, and the break drops one from the list;
   - it is always skipped.

   A test that compares two copies meant to be kept alike catches a change to one of them, and that is enough.

   Before you call a claim proven, compare what the tests set up with what the claim covers, and try the case they leave out: two where they have one, several at once where they have each alone, the field or the file they never fill, the thing gone where they only change it. It is a gap only when a plain break makes the claim false there.

   A plain break is a slip that someone who edits that line could make without a thought of the tests. It leaves a part out, turns it round, gives a value the claim names another one, or puts a neighbour in its place, as another field that mostly agrees. Where a loop handles several, an indent, a `return` or `=` for `+=` leaves only the first or the last; an indent also puts a step under the condition above it; a slice added to a list is no slip. For a claim that something does not happen, a line already there does it in one place the claim covers, as a write put above the refusal. Else it moves a line only for a claim about order, "once it holds the lock" among them, and changes a character of a pattern only when the claim names it or an ordinary value has it.

   A condition made up so that the tests' own case stays right is a new rule and no plain break: no test holds them all. So where the code has no condition, as for a badge that is always blue, one test proves the claim.

   Don't stop at the first gap: one left out comes back the next time. See whether each breaks a claim of another unit you were given too.

   A break counts only when it makes false what the unit says, and is left out when you can name a unit of any record that says more exactly what it breaks: it is judged there. When both say the same, judge it here. Leave out the break and never the claim, which keeps its anchors and its proofs. So in a unit that sums up what others decide, as one of purpose or scope does, a claim is proven by one test that sees it happen.

   Where the code tells cases apart, one case of a claim about all of them, or a test that a thing happens when the claim is that nothing else does, tests the claim and does not prove it.

   Before you call a claim unproven, look once for a test that is not linked: search the tests for what they would call the code by, such as its command, its function or its message, and follow the likeliest with each break the proofs miss. When such tests catch all of them, the claim is only not linked, a mark of its own. When they catch some and no test the rest, split the claim, so that the part they catch goes back to sync. Name the tests in the note, with their file.
4. **Use each place where it truly serves a claim, and only there.** A place that serves none is left out, and the command reports it. Don't find it a claim to be kind: a test of a neighbouring behaviour serves none.

An anchor may be the text of a skill, a prompt or a rule, or a line of a README that alone states a requirement: what an agent does is carried by the line that tells it so, and the order of a text by its headings. Such a claim holds once you have read the line, and one that something does not exist, such as a command, once you have searched and not found it: neither needs a test, and both have their own mark. One that a slip in a line already there could break is no such claim.

Read beyond the places as far as a claim needs it: what a test helper does, what the code calls. Don't go looking for better anchors, or for a second test of a claim that has its proof.

## 3. Try the breaks

What you read is what you expect; the run decides. Before you mark a claim, try its breaks:

1. Write the breaks of about three units to a temporary file outside the repository, and run `blueprint verify try --from /full/path/breaks-<record>.json` with ten minutes as the time the command may take. Name for each break all proofs of its unit. Put many in one call, as each call sets up a copy of its own. Make up the breaks as part 2 says, from the claims and the code, not from what the tests check; send also those you are sure of.
2. Read each `result` with its `output`:
   - `caught`: a proof, when an assertion failed, or the test hung or crashed while it ran. When the code no longer loads, make the break in another way.
   - `missed`: first see that the tests ran and that the break makes the claim false. One that changes nothing anyone can see is no gap. Then look for a test that is not linked, as part 2 says, and try the break again with the file of the likeliest: it tells unlinked from unproven.
   - `fails_anyway`: `output_without` shows which tests fail with no break. Send the break again without those, by an argument of the test runner that leaves them out or by naming the others, and follow them by reading. When all fail for one cause, it is the copy: say so in the report.
   - `not_tried`: send it again.
3. When the command is refused as the repository does not say how its tests run, or as the setup fails, judge by reading alone, and say so in the report with what the hint asks for.

## 4. Send the judgement

Write the JSON to a temporary file outside the repository, all the units of the batch in it, and run `blueprint verify judge --from /full/path/verify-<record>.json`: the session that started you may keep a file of its own there.

## 5. Report

Your reply goes to a session that did not see your work. Give:

1. the units in the `to_fix` of each reply, in that order: what is wrong, with the file and lines, and what would put it right;
2. the claims no test proves, one line each, those that would hurt most if they broke first, also those of a unit in `to_fix`. One whose test is only not linked goes under 1. Then, apart, those that need no test;
3. the `table` of each reply, as it is;
4. the units it recorded, those with `written` true: the command changed their links files, which are to be committed with the rest;
5. each exception or detail that another unit settles and the unit doesn't cite, with both names;
6. how many breaks you tried and how many no test caught at first, or that you judged by reading alone, and why;
7. what you could not tell.
