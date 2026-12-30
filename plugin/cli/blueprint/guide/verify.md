# Verify the links of units

A unit is one decision of a record. Someone linked it to the lines that carry it out (anchors) and to the tests that prove it (proofs). You judge that link and nothing else: whether the anchors carry what the unit says, and whether the proofs would catch it breaking. Assume the link is wrong until the text of the code and the test shows it is right.

You judge; the `blueprint` command does the rest: it gives the unit with the text of each place, holds the form, gives the verdict and records it. Change no file of the repository, link nothing, reword nothing, and run no test.

What to verify is what the skill `/blueprint:verify` was given.

## 1. Get the units

1. `blueprint verify schema` returns the form of a judgement and what each word in it means. Judge with those words.
2. `blueprint verify show` names the units that wait, by record, and apart from them those judged before that have a claim with no proof, which wait again once sync links them anew, after a change or to a new test. Take the ones you were asked for, also one that does not wait; with none named, all that wait, a record at a time.
3. `blueprint verify show <record> --unit D003 --unit D004` gives each unit, the wording of the units it cites, and its anchors and proofs with their text, each under an id. Take about eight at a time.

## 2. Judge each unit

1. **Split** the title and the statement into claims: each thing that can be true or false by itself. "Only", "never", "every", "without" and a list that reads as complete are claims too. Each item of a list is a claim, and so is each case a sentence joins: "an anchor or a proof changed or was lost" is four. Do it from the unit, before you look at the places.
2. **For each claim, find the anchor that carries it.** Read the lines. A heading, a name, a comment or a call to the code that does it is not the code that does it. When the lines call something, open that and see. A claim of something absent needs no anchor.
   For a claim about all cases ("every", "only", "always", "never", "means"), look for the case that breaks it: list what the claim covers with a search, such as every command that writes or every caller, and read each. One is enough to break the claim, though every anchor looks right.
3. **For each claim, look for a proof.** Go through the code that carries it part by part: each condition, each value, each case, each thing it reads or gives. For each part, make up each plain break, as told below, that makes the claim false. The changed code still runs: one that no longer loads fails every test and tells nothing. Follow the tests, line by line, with that change in place. Does an assertion fail? Only then is it a proof. If a plain way to break the claim leaves every test green, the claim is not proven: list the tests that catch some other way, and name in the note each way they miss. When the note is too short for all of them, split the claim, so that each part has its own; never leave a gap out for want of room. A test does not test the claim at all when:
   - the test puts a stand-in where the changed code is, or never reaches it;
   - it asserts something that stays true, such as an exit status that the broken case also gives;
   - it looks for words in a file, unless the claim is about those words;
   - it is always skipped.

   Before you call a claim proven, compare what the tests set up with what the claim covers, and try the case they leave out: two where they have one, several at once where they have each alone, the field or the file they never fill, the thing gone where they only change it. This is where a gap hides, but a case left out is a gap only when a plain break makes the claim false there and every test stays green.

   A plain break changes one part as it stands: it leaves the part out, turns it round, gives a value the claim names another one, or puts a part's neighbour in its place, such as the other field or the first for the last. For a claim that something does not happen, it makes that thing happen in one place the claim covers; for one that something does not matter, it makes it matter. A new rule thought up so that the tests' own case stays right is no plain break: there is always one more of those, and no test holds them all.

   Don't stop at the first gap: name all of them, as one left out comes back the next time the unit is judged. A gap lies in the code and the tests, so see whether it breaks a claim of another unit you were given too.

   A break counts against a claim only when it makes false what the unit itself says. A detail that this unit only sums up or cites, and another settles, is judged there: leave it out only when you can name that unit, from those you were given or those this one cites. What this unit states itself counts here, though another says it too.

   One case of a claim about all of them, or a test that a thing happens when the claim is that nothing else does, tests the claim and does not prove it.

   Before you call a claim unproven, look once for a test that is not linked: search the tests for what they would call the code by, such as its command, its function or its message, and follow the likeliest with each break the proofs miss. When such tests catch all of them, the claim is tested and only not linked, which is another mark than a claim no test proves. When a break is left that no test catches, the claim is unproven all the same. Name the tests you found in the note, with their file.
4. **Use each place where it truly serves a claim, and only there.** A place that serves none is left out, and the command reports it. Don't find it a claim to be kind: a test of a neighbouring behaviour serves none.

An anchor may be the text of a skill, a prompt or a rule: what an agent does is carried by the line that tells it so, and the order of a text by its headings. Such a claim seldom has a proof, and that is no fault of the link.

Read beyond the places as far as a claim needs it: what a test helper does, what the code calls. Don't go looking for better anchors, or for a second test of a claim that has its proof; in a note, say what is missing.

## 3. Send the judgement

Write the JSON to a temporary file outside the repository, all the units of the batch in it, and run `blueprint verify judge --from /full/path/verify-<record>.json`: the session that started you may keep a file of its own there. When it refuses, do what its hint says.

## 4. Report

Your reply goes to a session that did not see your work. Give:

1. the units in the `to_fix` of each reply, in that order: what is wrong, with the file and lines, and what would put it right;
2. the claims no test proves, one line each, those that would hurt most if they broke first, also those of a unit in `to_fix`; and how many units `verify show` named as judged before. A claim whose test is only not linked is none of these: it goes under 1;
3. the `table` of each reply, as it is;
4. the units it recorded, those with `written` true: the command changed their links files, which are to be committed with the rest;
5. what you could not tell.
