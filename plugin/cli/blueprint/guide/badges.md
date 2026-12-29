# Blueprint's badges in a README

Two pictures on the README say how far the repository's records are built: **units**, how many are planned, implemented, verified and stale, and **spec coverage**, how much of the code and of its tests the units cover. A GitHub workflow draws them again on each merge to the default branch, with the Blueprint release the repository pins, and keeps them on the branch `badges`. They need no service outside GitHub, so they show in a private repository too, to whoever may read it.

The commands count, draw and write the workflow. Yours are the two choices that take judgement: which files are the code, and where the badges go.

## 1. See what they would say

The badges need GitHub: when `git remote get-url origin` names no address on github.com, say so and stop.

`blueprint badge show` returns the numbers now. `spec` is null while the repository has not said which files are its code.

## 2. Name the code, for spec coverage

Skip this when the user wants the units badge alone, or when `spec` is not null and they did not ask to change which files count.

1. Look at the repository and propose which folders hold its code, which its tests, and what to leave out, such as a lock file, a license or generated files. A folder of documents or settings is not code. The user decides.
2. Add the table to `.workbench.toml`, below the section `[blueprint]`. An entry is a file, a folder or a git pattern:

   ```toml
   [blueprint.coverage]
   code = ["src"]
   tests = ["tests"]
   leave_out = ["*.lock"]
   ```

3. `blueprint coverage show` counts by it. A file in `outside` is linked to a unit but not named: ask whether it belongs. A low share is no fault, as some code needs no unit.

## 3. Write the workflow

`blueprint badge setup` writes it and returns the lines for the README in `readme`. Run it again at any time: it brings its own file up to date. When it is refused, do what the hint says. When `own` is true, the repository has made the workflow its own and it was left alone: say so.

## 4. Put them in the README

- Take the address and the link of each from `readme`, and write them in the form the README's other badges have: Markdown as given, or an `<img>` in an `<a>` inside HTML.
- The two go together on a line of their own, under the line that holds badges for tests, coverage or the release. In a README with no badges, they go under its title.
- Badges of Blueprint that are there already stay where they are.
- Take out an older badge of the same numbers, such as one of the units implemented; a badge of test coverage is not one.

## 5. Land it

When nothing changed, say so and stop. Else commit the workflow, the README and `.workbench.toml` as the repository's rules say, usually through a pull request. When the badges are new, tell the user that they look broken until the first run after the merge, a minute or two.

Then look at that run: `gh run list --workflow blueprint-badges.yml --limit 1`. A run that could not write leaves the badges as they were and fails no check, so read its log. When the push was refused, a rule of the repository covers the branch `badges`: tell the user, whose settings those are.
