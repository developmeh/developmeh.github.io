+++
title = "I Made a Thing: CodeQL for Crystal, and How Often It Cried Wolf"
template = "page.html"
weight = 0
draft = true
date = 2026-12-24
updated = 2026-12-24
[extra]
desc = "CodeQL doesn't know Crystal, so my agents built it an extractor from the compiler's parser. Then I had to find out how much of what it flags is real, and the answer was humbling."
keywords = "CodeQL, Crystal, crystal-lang, static analysis, security queries, extractor, ground truth, false positives, mutation, correctness, Rattle, agents, burl"

[taxonomies]
topics = ["Crystal", "Security", "Agentic AI", "Testing"]
+++

# I Made a Thing: CodeQL for Crystal

I have been on a correctness kick for most of this year. burl mostly builds itself now, agents write the code, and I gate at the release with tests, overnight mutation runs and a picture oracle instead of reading each merge. That tells me whether the thing does what it says, and nothing about whether somebody can make it do something else, a question that got a lot more interesting once people started opening notebooks other people sent them.

So on December 10th I asked for security queries over burl's Crystal code, and the answer came back fast. CodeQL has no Crystal support at all, no extractor and no library to start from. A coworker of mine likes to say that when you explore an ambiguous space you build the instrument that doesn't exist yet, so we built it. My words in the plan were "for now we are going to make this ours and then promote it if it works." Two weeks later it's public as [developmeh/codeql-cr](https://github.com/developmeh/codeql-cr), and its description calls it "An experiment, not a scanner to rely on." I wrote that line on purpose, and the rest of this post is probably the long version of why.

I should say upfront that I wrote very little of this code. Claude sessions did, in lanes, and I made the calls when they asked. I'm happy to say so out loud, and I think the way we checked the agents' work is the interesting part anyway.

## Wait, What Is an Extractor?

When CodeQL runs a query it reads a database built from your code, and a language's extractor is the program that builds that database. I think of it like a library's card catalog, where the extractor is the person filling out a card for each book so you can search the drawer later without pulling every book off the shelf. The extractor walks each source file and writes rows (CodeQL calls the files TRAP) for each node of the syntax tree, and a schema (the dbscheme) says what tables exist. Then you write queries in QL against those tables, and QL feels a lot like SQL if SQL had classes and recursion.

GitHub built Ruby's extractor on tree-sitter. Crystal ships its parser inside the compiler (`compiler/crystal/syntax`), and burl already had a little tool that required it, so my second ruling was to use the compiler's parser. That makes the extractor a Crystal program that parses Crystal the way Crystal does. The first version extracted burl's backend, 313 files, in about five seconds without a single parse failure, and I'll admit that surprised me more than it should have.

The dbscheme isn't written by hand either, it gets generated from the compiler's AST node classes, and a check counts the nodes two separate ways and fails if the counts disagree. I like a check like that since the agent can't just say it worked.

## The Part Where You Read the License

This is the least fun section, but you should know it. The CodeQL CLI is GitHub's, it's closed and it can't be redistributed. Its terms let you analyze a codebase under an OSI-approved license, and they only allow creating databases in CI when that codebase is "hosted and maintained on GitHub.com." burl is MIT, but I do my work on sourcehut and GitHub is the mirror, so the lane brought it to me as a question and I said "Yes, run it on GitHub." That's my reading for my project. Read the CLI's `LICENSE.md` yourself before you point it at yours.

nixpkgs has `codeql`, but it's unfree so it isn't in any binary cache, and building it costs about 8 GiB of store. burl's checks aren't allowed to depend on it at all, and a recipe fails if the CLI appears in the closure of any check. Here is one of those places where I'm bending nix a little to keep a license promise.

## The Demo Was Too Clean

The first thing the agents made was a demo, a 201-line toy app with planted bugs and safe look-alikes. Eleven planted cases, all eleven came out the way they were planted. It's great for a blog post and nearly useless as evidence, because whoever planted the bugs also wrote the queries.

To its credit the demo was honest about its limits, and I learned more from them than from the eleven passes:

- The parser knows no types, so a call is matched by its name. The SQL query flagged an `Int32` it had no way to know was safe.
- The parser doesn't recover from errors, so one missing paren drops the whole file.
- Crystal writes a lot of code with macros, and the parser only sees the macro call. On burl's backend there are 2,718 methods that exist only because a macro wrote them. A separate opt-in tool asks the compiler for the expansions now, but the security queries still read the written code.

## 176 Places, Two Bugs

Then we ran the first three security queries (shell commands, SQL, and file paths built from values) over burl's backend and UI. They named 176 places, and I didn't read 176 places. A lane wrote a triage of each one, then a second agent in a support seat read the source again and wrote a ruling on that triage, and I read the ruling.

- **118 were noise:** constants, helpers that return fixed text, `?` placeholders and integers.
- **56 were fine as is,** each with its reason written down.
- **2 were real,** both in how a file path gets built.

A third real problem turned up beside the list, from reading the code around it, in a spot the queries couldn't see since the SQL was built a line earlier. All three were fixed in one commit on December 12th and released in v1.84.0. I'm leaving out what they were, partly since burl's rule is that a finding stays inside until I say so, and partly since the count is the part that matters here. The queries named 176 places and 2 were real, which is about 1 in 90.

## Turning the Scanner Off

When results first went up to GitHub's security tab, 128 SQL alerts and 82 path alerts showed as High, and 3 more as Critical. The Critical ones weren't vulnerabilities, and a syntax-only query had claimed a severity it couldn't back up. We narrowed the queries and dropped them to Medium, and a week later the count was 27 alerts, 14 false, 12 from environment variables the user sets anyway, 1 I accepted, and 0 real.

That's when I wrote the bar down, on December 20th: "at a minimum we should be able to prove the OWASP top 10 for crystal but I cannot really promote this work if its just going to generate noise." It wasn't meeting that bar, so the list of queries GitHub runs on burl has been empty since that day, on purpose. A query only goes back on when it raises no false alarm on burl or on the test set I'll get to below, and none has gotten back on yet.

If you do this yourself, watch the security tab after you turn queries off. GitHub now says 11 of those alerts are "fixed," and nobody touched the code for them, the queries just stopped running.

## The Engine Found More

The queries on master follow a value inside one method, and through calls inside one class or module of one file. A value kept in an instance variable or handed to another object is lost, and on burl that's most values. So a cloud session built an engine in nine slices on CodeQL's shared control-flow, SSA and data-flow libraries. SSA means each variable is assigned once, so a value is easy to follow. The slice called E4 was the first where a query could follow a value into a method of another object in another file, and that's where I assumed the real bugs were waiting.

On burl the engine reached 33 places the older queries couldn't, and all 33 were false alarms. Later fixes brought it down to 12 places with still nothing real, and it's sitting on a branch, unmerged and not in the public copy.

The note the builder left about those 33 is what stuck with me, that reading three of the rows would have shown what was wrong in minutes. The tests had been green the whole time, and all they proved was that the answers were stable from run to run. On December 19th I wrote "I need a lane to think through how to write test and make sure this codeql is writtent to actually catch real things," typos and all, and the work changed direction from there.

## Ground Truth, Then a Test Nobody Could Tune For

The first fix was a ground-truth set of tiny Crystal programs that each hold one flaw, and for each one a twin with one change that makes it safe. There are 320 rows in it now. A deliberate break of one line in the query library has to turn a named case red, so it's the mutation testing idea pointed back at the queries. On that set the syntax queries report 113 of 128 flaws and wrongly report 25 of 138 safe lines. Don't get excited about that though, the queries were tuned on that set and it says very little about new code.

The second fix was a test nobody working on the queries had seen. The lane took 29 published flaws from Ruby and Python projects and rewrote them in Crystal without looking at the queries. The rule for choosing them, and a prediction of which ones would be found, were both committed before the first run. It found 5 of the 29, exactly the five predicted, and the 24 predicted misses were all missed. A 30th couldn't be written in Crystal at all. I also ran eight published advisories for Kemal, a Crystal web framework, and it caught zero.

That 5 of 29 is the first number in the README now, and I'd rather people see it before anything else.

## Proof, Instruments and the Contract Problem

Anthropic shipped [Rattle](https://github.com/anthropics/rattle) on December 17th. It's a Rust-like research language where each function carries contracts and a proof checker (AnTT) has to accept them before a verified build succeeds, all the way down to the x86 executable. Rattle sits at the far end of the correctness spectrum from what I built. My queries are a reading list with a measured hit rate, and Rattle proves the code.

But [The New Stack's write-up](https://thenewstack.io/anthropic-rattle-verified-language/) points out that an agent could weaken a function's contract to cover for a bug, and the proof would still pass. Anthropic's advice is to have people review the contracts. I ran into a version of that problem. Our tests were written by the same agents that wrote the queries, so they shared the queries' blind spots and stayed green while being wrong. What fixed it for me was writing the prediction down before the run, where nobody could adjust it after seeing the results. I suspect deciding what counts as correct before anyone knows the answer is the part of a contract you can't hand to the agent.

I doubt Crystal gets Rattle-style proofs any time soon. What it can get is instruments with their miss rates published next to them, and I think that's about as far as most of us writing code with agents can get today.

## Rubber Meets the Road

What I don't know yet:

- Is this useful to anyone but me? It's MIT and public, and there are eight "good first issue" issues open on it, but nothing is merged there directly. An accepted change gets applied in burl, comes back with the next copy, and you're credited as co-author.
- How much the engine would help on code that isn't burl, since on burl it mostly found things that weren't there.
- Does the Crystal community want it? As far as I can tell nobody else has CodeQL for Crystal, and the forum has been arguing about AI-written PRs all year, so I'll probably post there next and find out.

If you write Crystal and want to try it, the README walks through `nix develop` and building the pack. If it flags a lot in your code, read the rows before you believe them.
