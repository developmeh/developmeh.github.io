+++
title = "Where Human Attention Goes in an Agentic SDLC"
template = "page.html"
weight = 0
draft = false
slug = "human-attention-agentic-sdlc"
date = 2026-12-21
updated = 2026-12-21

[extra]
desc = "Stats from 1,450 agent questions answered in a Burl notebook: how often I take the recommendation, and what that says about where human review belongs in an agentic SDLC."
keywords = "AI agents, SDLC, code review, feature review, Burl, Claude, agent questions, human in the loop"
enable_discussions = false

[taxonomies]
topics = ["Agentic AI", "Developer Experience"]
+++

# Where Human Attention Goes in an Agentic SDLC

Back to thoughts on the future of SDLC and this one comes from stats I have been tracking with Claude and Burl using more traditional NLP and ML.

To set the stage a question is an entry in a Burl notebook where one of the many agents poses a non-blocking question to me during their work streams. The way Burl and its SOP guide the agents is to continue working even if it has a question by recording it and moving on. So I generally review this feedback and respond at my convenience. Answering sends the response back to the requesting agents and unblocks them.

Formally a question is a markdown extension I invented.

```
## Q3. Does Notes of include archived children? {single}

- [ ] (Recommended) No: archived notes leave the tree for Archive, so Notes of gives what you see under the note
- [x] Yes, with with status "archived" to pick them out
- [ ] Other: ___

## Q4. Marks on your own verbs (they mark, never stop the verb) {multi}

- [ ] (Recommended) A verb named like a reading step that writes: "Errands of {n: note} is named like a reading step, which only reads, but line 6 writes (Move). Name it for what it does, starting with Move, Make or another action."
- [ ] (Recommended) A verb named like a reading step that gives no list: "Errands of {n: note} is named like a reading step, which gives a list, but this verb gives none. Name it for what it does."
- [x] Other: this feels like an overreach and we would need a huge vocab to do this correctly without being prescriptive
```

These render as interactive buttons in a notebook and let them stand out as action items across all notes. But if you use Claude these should look very similar to what the CLI produces and then blocks on. {single} and {multi} simply inform on if the interaction allows one or more check-marks.

Since Oct 30th 2026 I have answered 1,450 questions, with recommendations taken 1,003 of 1,328 times (76%) and a median answer time of 35 minutes. The other 325 items where recommendations were not taken are a mix of selecting a non-recommended option or engaging the agent with remarks on the plan that created the question. This is also instructive as it gives a pattern of when planning may need more attention and a possible context reset to avoid carrying any previous decision baggage.

Instead of generalized code reviews I do this level of feature review. This project does not use formal spec driven development and these are emergent decisions and designs. The SOP dictates that even though we do not do spec first we retroactively populate the final plan as an "always current" document of fact. So every feature has a PLAN section and a WORK section, where the PLAN is the current statement of fact and not a log, while the WORK section is how the sausage was made.

<div class="mermaid">
---
title: Setup
---
%%{init: {"flowchart": {"wrappingWidth": 110, "nodeSpacing": 20, "rankSpacing": 30, "padding": 8}}}%%
flowchart LR
    A[Paul writes the Spiritual Goal and guidance] --> B[Paul gives the Coordinator a feature intent]
    B --> C[Coordinator writes a thin PLAN in the notebook]
    C --> D[Coordinator briefs a slice to each lane agent]
</div>

Of these decision points 77% occur as part of the PLAN section, which tells us that these decisions are what the final feature review needs to cover, along with the code they influenced. If I was doing a regular code review these are the things I would infer or request feedback from the author about. The difference is the scale, because a release covers many merges, so I will review at the release point and skip the merge point.

There is a question these numbers cannot answer yet. Taking a recommendation 76% of the time could mean the agents are well calibrated to the product, or it could mean I agree too easily with whichever option sounds most confident. From the outside those two look the same. One way to separate them would be to read the 325 answers where I did not take the recommendation and follow what happened to those features afterward. That leads to the next phase of better attention delegation. There we determine if a decision point is a formality of the model requesting unnecessary feedback, or a real fork that should be escalated to me.

## What I am testing

My first hypothesis is that this kind of detail is developed over the life of a product. I use the term "Spiritual Goal" in my technical design docs. It describes something less tangible that represents a technical bounded context and informs most of the ambiguous decisions. It can be developed over a month or two of greenfield work and then maintained for the life of the product. The "formality test" is the check on this idea, because if these questions turn out to need fresh judgement each time, then that spirit is not steering as much as I think it is.

My second hypothesis is that centralizing this kind of context orientation will give way to easier refactoring. We can change or refine the "spirit" in one place and allow all future work to evolve without extra reminders. It is all hypothetical, but as it stands the numbers look good.

Much of this work also includes some extraneous opinions about the dev cycle loop and multiple agents, and it is the reason I have been tracking in such detail since August. Agents produce patterns of text, and just as in the times before LLM chats we used some clever maths to make meaning from blobs of text, those tools still exist. That loop is much cheaper than having an agent be self-referential about its tasks. Consider an ADHD kid like me trying to use a calendar to keep me on schedule. It is a nice idea but it tends to fall flat when I get distracted or lazy. Agents do both of those things a lot, and a prompt from itself to get its work done does not guarantee it will not just find a way to quit early. This is also why the numbers above come from the notebook records, they are either right or wrong and tell the story as facts in time.

<div class="mermaid">
---
title: One work stream
---
flowchart TD
    A[Lane agent works and logs WORK in the notebook] --> B{Does the guidance already answer it?}
    B -->|Yes| C[Record DECIDED as a formality and cite the guidance]
    B -->|No, a real fork| D[Ask a question with a recommendation]
    D --> E[Lane keeps working, non-blocking]
    D -.-> F[Paul answers at his convenience]
    F -.-> G[Answer unblocks the lane]
    C --> H[Commit]
    E --> H
    G --> H
    H --> I[Machine checks gate the merge, no human merge review]
    I --> J[Fold the outcome back into the PLAN as current fact]
</div>

## What comes next?

Well, some practicals, where the notebook starts to directly track code changes to decisions. When a feature review arrives I can visually do a code review only on the sections with smells in the feature. Since the LLM does a good job of creating code that works I am not looking for bugs or gross omissions anymore. I am looking for convolution of solution, over-reach and expanding misses in the original design before release. All of these happen today but the cost breakdown is different. We iterate at the pace we do so we can trap the design misses through feedback loops. The refactor cost is much lower but now we have more code than we need most of the time. So I need to be able to track concept containment. The nice part is this review ends up as more training data because I will have a clear chain of provenance from a PLAN to a WORK to a decision to a chat-log to a review and that's the new cycle.

<div class="mermaid">
---
title: Release review
---
flowchart TD
    A[Questions, answers, decisions and chat logs] --> B[Text analytics: recommendation taken, reversals, formality test]
    B --> C[Feature review at the release]
    C --> D[Paul reads only the sections that smell]
    D --> E{Accepted?}
    E -->|Yes| F[Enable the feature in the release]
    E -->|Findings| G[Record REVERSED or a finding against a decision]
    G --> H[Follow-up slice for a lane agent]
    F --> I[Refine the Spiritual Goal in one place]
    H --> I
    I --> J[The review becomes training data and the cycle starts again]
</div>
