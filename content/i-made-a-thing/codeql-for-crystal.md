+++
title = "CodeQL for Crystal"
template = "page.html"
weight = 0
draft = false
date = 2026-12-24
updated = 2026-12-24
[extra]
desc = "CodeQL doesn't know Crystal, so my agents built it an extractor on the compiler's own parser instead of tree-sitter. What it finds says as much about the bugs I assumed I was hunting as it does about the queries."
keywords = "CodeQL, Crystal, crystal-lang, static analysis, extractor, compiler parser, tree-sitter, macros, taint, ground truth, security queries, correctness, Rattle, agents, burl"

[taxonomies]
topics = ["Crystal", "Security", "Agentic AI", "Testing"]
discussion_number = 68
discussion_url = "https://github.com/orgs/developmeh/discussions/68"
+++

# CodeQL for Crystal

I have been on a correctness kick for most of this year. burl mostly builds itself now, agents write the code, and I gate at the release with tests, overnight mutation runs and a picture oracle instead of reading each merge. That tells me whether the thing does what it says, and nothing about whether somebody can make it do something else, a question that got a lot more interesting once people started opening notebooks other people sent them.

So on December 10th I asked for security queries over burl's Crystal code, and the answer came back fast. CodeQL has no Crystal support at all, no extractor and no library to start from. A coworker of mine likes to say that when you explore an ambiguous space you build the instrument that doesn't exist yet, so we built it. My words in the plan were "for now we are going to make this ours and then promote it if it works." Two weeks later it's public as [developmeh/codeql-cr](https://github.com/developmeh/codeql-cr), and its description calls it "An experiment, not a scanner to rely on."

I should say upfront that I wrote very little of this code. Claude sessions did, in lanes (one agent session working one piece of a plan), and I made the calls when they asked. I'm happy to say so out loud, and I think the way we checked the agents' work is a big part of the story anyway.

## Wait, What Is an Extractor?

When CodeQL runs a query it reads a database built from your code, and a language's extractor is the program that builds that database. I think of it like a library's card catalog, where the extractor is the person filling out a card for each book so you can search the drawer later without pulling every book off the shelf. The extractor walks each source file and writes rows (CodeQL calls the files TRAP) for each node of the syntax tree, and a schema (the dbscheme) says what tables exist. Then you write queries in QL against those tables, and QL feels a lot like SQL if SQL had classes and recursion.

## The Compiler, Not Tree-sitter

This is the part I keep coming back to. GitHub built Ruby's extractor on tree-sitter, which is a grammar that lives outside the language and is maintained by somebody else. Crystal ships its parser inside the compiler (`compiler/crystal/syntax`), and burl already had a little tool that required it, so my second ruling was to use the compiler's parser. That makes the extractor a Crystal program that parses Crystal the way Crystal does, with no second grammar to drift away from the language.

It ended up reaching further into the compiler than I planned:

- **The schema comes from the compiler.** The dbscheme isn't written by hand, it gets generated from the compiler's AST node classes for the exact Crystal version burl builds with (1.21.0). A check counts the nodes two separate ways, 227,517 nodes of 76 classes on 318 files the day it landed, and fails if the counts disagree. I like a check like that since the agent can't just say it worked.
- **It's fast.** The first version extracted burl's backend, 313 files, in about five seconds without a single parse failure, and I'll admit that surprised me more than it should have.
- **Macros come from the compiler too.** Crystal writes a lot of code with macros (`getter`, `property`, `record`), and a parser, any parser, only sees the macro call. tree-sitter can't help with that either. A separate opt-in tool asks the compiler for what each macro call expands to and loads it beside the written code, tied back to the call. On burl's backend that's 2,718 methods that exist only because a macro wrote them.
- **So do resolved calls.** The parser knows no types, so a call is matched by its name. Another tool runs the compiler's semantic pass and records which method each call reaches. This one surprised me. When slice 5 (the fifth step of the plan) read the backend's 187 rows a second time by what the compiler resolved, every call the queries matched by name went where its name said, so resolved calls neither added a row nor removed one. Types are a separate question, whether the value pasted into the SQL or the path is a constant or a number instead of a string. Those would have removed 59 rows, all of them rows the triage had already called noise, and left the other 76 noisy rows alone.

To be exact about who does what, the parser builds the database and the security queries read only what the parser saw. The compiler supplies the schema's shape, the macro expansions and the resolved calls, each as something you opt into. That split keeps the extractor quick and independent of a project's build, and it means the heavier compiler passes are there when a query needs them.

## The Part Where You Read the License

This is the least fun section, but you should know it. The CodeQL CLI is GitHub's, it's closed and it can't be redistributed. Its terms let you analyze a codebase under an OSI-approved license, and they only allow creating databases in CI when that codebase is "hosted and maintained on GitHub.com." burl is MIT, but I do my work on sourcehut and GitHub is the mirror, so the lane brought it to me as a question and I said "Yes, run it on GitHub." That's my reading for my project. Read the CLI's `LICENSE.md` yourself before you point it at yours.

nixpkgs has `codeql`, but it's unfree so it isn't in any binary cache, and building it costs about 8 GiB of store. burl's checks aren't allowed to depend on it at all, and a recipe fails if the CLI appears in the closure of any check. Here is one of those places where I'm bending nix a little to keep a license promise.

## What CodeQL Is Good At

CodeQL is very good at one kind of question. Does a value that came from somewhere I don't trust reach somewhere it can do harm, without passing through something that makes it safe? CodeQL calls those the source, the sink and the sanitizer, and if the bug has that shape, and the query knows the source and the sink, it finds it.

The ground-truth set shows that well. It's tiny Crystal programs that each hold one flaw, and for each one a twin with one change that makes it safe, 320 rows now. On that set the syntax queries report 113 of 128 flaws and wrongly report 25 of 138 safe lines. The queries were tuned on that set, so those numbers say very little about new code, but they do say the queries see the shapes they were written for. Each line of the query library is also broken on purpose, one at a time, and the break has to turn a named case red. That's the mutation testing idea pointed back at the queries.

Then the lane tried code nobody working on the queries had seen. It took 29 published flaws from Ruby and Python projects and rewrote them in Crystal without looking at the queries, with the rule for picking them and a prediction for each one committed before the first run. It found 5 of the 29, and they were exactly the five predicted. The 24 misses were predicted too, each with a reason:

- **6** pass a value through another object or keep it in an instance variable, and the queries on master don't follow a value that far.
- **6** reach a sink no query knows, mostly an ORM's `order` and `where`, Ruby's `OpenURI` and Python's `requests`, none of which exist in Crystal.
- **3** start from a source no query knows, a socket read or another server's answer.
- **8** have a shape no query reads at all, like a boolean option, a cipher mode or a default in a table.
- **1** stops at a path join.

So the five hits were the cases that fit the source to sink shape inside code the queries could follow, and everything else was a shape or a library the queries were never taught. Writing the misses down before the run is what makes this useful to me. It's a map of what the tool covers.

## The Bugs I Assumed I Was Hunting

The first three queries (shell commands, SQL, and file paths built from values) named 176 places in burl. A lane triaged each one and a second agent in a support seat (a reviewer that doesn't write code) read the source again and ruled on the triage. 118 were noise, mostly text the source fixes, 56 were fine with a reason written down, and 2 were real, both in how a file path gets built. A third turned up beside the list from reading the code around it, where the SQL was built a line earlier than the query looks. All three were fixed in one commit on December 12th and shipped in v1.84.0. I'm leaving out what they were, since burl's rule is that a finding stays inside until I say so.

After that the lane went looking for real Crystal advisories, from Crystal itself, Kemal, Noir, LavinMQ, Mango, hetzner-k3s and Invidious. Of the ones nobody had read before, none falls in a category we have a query for. They're memory and type problems in the standard library, access control, authentication and the like. I also replayed eight Kemal advisories I had already read, and none was caught. To be fair that's a couple of dozen advisories, which is a small sample, but it lines up with what burl showed me.

I went in assuming the bugs worth finding in Crystal look like the injection bugs I know from Ruby and Python, strings pasted into SQL or a shell or a path. CodeQL is great at those, and on burl it found the path ones. But a lot of Crystal's real bugs seem to live somewhere else, and the 5 of 29 was measuring Ruby and Python shaped bugs written in Crystal more than it was measuring Crystal. I read that as my assumption showing more than a problem with the tool, though I'd want more advisories before I said it louder.

## Following Values Further

The queries on master follow a value inside one method, and through calls inside one class or module of one file. A value kept in an instance variable or handed to another object is lost, which is the first cause on that list of misses. So a cloud session built an engine in nine slices on CodeQL's shared control-flow, SSA and data-flow libraries. SSA means each variable is assigned once, so a value is easy to follow. The slice called E4 was the first where a query could follow a value into a method of another object in another file.

On burl the engine reached 33 places the older queries couldn't, and none of the 33 was a real bug. Later fixes brought it to 12 places, still with nothing real. I think that fits the rest of this. Following values further is only as good as the list of sources and sinks you follow them between, and burl's sinks were already the ones the syntax queries covered. The engine is on a branch and isn't in the public copy until it earns its way in.

The builder's note about those 33 changed how the work went. Reading three of the rows would have shown what was wrong in minutes, and the tests had been green the whole time, because all they proved was that the answers were stable from run to run. On December 19th I wrote "I need a lane to think through how to write test and make sure this codeql is writtent to actually catch real things," typos and all, and that's where the ground-truth set and the blind test above came from.

## Keeping the Alerts Honest

The first upload to GitHub's security tab marked 128 SQL alerts and 82 path alerts as High, and 3 more as Critical, and none of the Critical ones was a vulnerability. A syntax-only query had claimed a severity it couldn't back up. We narrowed the queries and dropped them to Medium, and a week later there were 27 alerts, 14 false, 12 from environment variables the user sets anyway, 1 I accepted, and 0 real.

On December 20th I set the bar: "at a minimum we should be able to prove the OWASP top 10 for crystal but I cannot really promote this work if its just going to generate noise." So the list of queries GitHub runs on burl is empty for now, on purpose, and a query goes back on when it raises no false alarm on burl or on the ground-truth set. I can still run them by hand, I just don't want a dashboard full of things nobody should act on. If you do this yourself, watch the security tab after you turn queries off. GitHub now says 11 of those alerts are "fixed," and nobody touched the code for them.

## Proof, Instruments and Deciding What to Look For

Anthropic shipped [Rattle](https://github.com/anthropics/rattle) on December 17th. It's a Rust-like research language where each function carries contracts and a proof checker (AnTT) has to accept them before a verified build succeeds, all the way down to the x86 executable. Rattle sits at the far end of the correctness spectrum from what I built. My queries look for known shapes, and Rattle proves the code meets its contract.

But [The New Stack's write-up](https://thenewstack.io/anthropic-rattle-verified-language/) points out that an agent could weaken a function's contract to cover for a bug, and the proof would still pass. Anthropic's advice is to have people review the contracts. I ran into a version of that. A proof is only as good as the contract, and a query is only as good as the shapes and the sources and sinks you told it to look for. In both cases somebody has to decide what counts as wrong before anyone knows the answer, and I suspect that's the part you can't hand to the agent. For me it was writing the prediction down before the run.

I doubt Crystal gets Rattle-style proofs any time soon. What it can get is instruments with their coverage published next to them, so you know which kinds of bug they can see and which they can't.

## Rubber Meets the Road

What I don't know yet:

- What Crystal's real bugs look like in bulk. A couple of dozen advisories pointed away from injection, but I'd want a lot more before I wrote the next queries around that.
- Is this useful to anyone but me? It's MIT and public, and there are eight "good first issue" issues open on it, but nothing is merged there directly. An accepted change gets applied in burl, comes back with the next copy, and you're credited as co-author.
- How much the engine helps on code that isn't burl.
- Does the Crystal community want it? As far as I can tell nobody else has CodeQL for Crystal, and the forum has been arguing about AI-written PRs all year, so I'll probably post there next and find out.

If you write Crystal and want to try it, the README walks through `nix develop` and building the pack. Its first section is the 5 of 29 and the list of what it can't read, which is where I'd start too.
