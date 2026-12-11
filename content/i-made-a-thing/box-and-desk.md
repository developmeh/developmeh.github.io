+++
title = "Box and Desk: My Life Is Now About Finding Compute for My Agents"
template = "page.html"
weight = 0
draft = true
date = 2026-12-11
updated = 2026-12-11
slug = "box-and-desk"

[taxonomies]
topics = ["Agentic AI", "Agent Orchestration", "Nix", "AWS", "Developer Experience"]

[extra]
seo_title = "Box and Desk: Finding Compute for Parallel Coding Agents with Nix"
schema_type = "TechArticle"
desc = "Running a fleet of parallel coding agents moves the bottleneck from tokens to builds. How nix lets burl hand any build to any machine, why that makes an AWS build box that deletes itself cheap and fast, how the box reports its state back over kwike without ssh, and what the fleet looks like from the coordinator's pane."
keywords = "parallel coding agents, agent fleet, Claude Code lanes, nix remote builders, nix derivations, builders-use-substitutes, ssh-ng store, distributed nix builds, NixOS user data, AWS build box, EC2 idle shutdown, terminate on shutdown, kwike, server-sent events, mTLS, fleet pane, build slots, burl"
sitemap_priority = "0.8"

[[extra.faq]]
q = "What is the bottleneck when you run many coding agents in parallel?"
a = "Builds, not tokens. Every agent wants to run the full check suite before it hands work back, and a full check of a mid-sized nix project can need more memory than a laptop has. Several of them at once exhaust memory long before they exhaust cores."

[[extra.faq]]
q = "Why does nix make remote builders practical?"
a = "A nix build is a derivation: a recipe whose every input is named by a hash. Any machine of the same system type can run it and produce the same store path, so the laptop can hand a build to whichever machine has room, and the result comes back as an ordinary path in its own store. With builders-use-substitutes the builder fetches inputs from binary caches itself rather than over the laptop's uplink."

[[extra.faq]]
q = "Why is terminating a nix build box cheap?"
a = "Nothing on it is unique. Its whole system is a NixOS configuration sent as user data and pinned to one release, its store is a cache of paths that exist in binary caches or on the laptop, and every output has already been copied back. Deleting the disk loses only a warm cache, and a new box answers in about 80 to 100 seconds."

[[extra.faq]]
q = "How do you watch a build box without keeping it awake?"
a = "Do not use ssh, because the box counts every ssh session as busy. The box runs a kwike daemon that posts a stat event every 30 seconds and streams events to the laptop over mutual TLS as server-sent events. The laptop holds one stream open and resumes from its cursor after a drop."

[[extra.faq]]
q = "Why not pin every build to the remote store?"
a = "Under an ssh-ng remote store every derivation that evaluation instantiates is a separate round trip. Evaluating one check took 3 seconds against the local store and 301 seconds pinned to the AWS box. Evaluate at home and send only the builds."
+++

# Box and Desk

I used to think the scarce thing in agentic development was tokens. Then I started running a fleet.

On a normal evening there are a couple of dozen lanes of burl work in my fleet's logs. A lane is one Claude Code session with one job: fix the recipe bugs, chase the idle CPU, kill the mutants in the change review code. A coordinator hands them briefs, takes their handoffs and asks me the questions only I can answer. That part works better than I expected. What I did not expect is that every single one of them wants to run `just check` before it says it is done, and that is where my evenings went.

So this is a post about plumbing. More precisely it is a post about the fact that my life now consists of finding more compute, and about why nix is the reason I can find it at all.

### The check is the cost

[burl](/projects/burl/) is a notebook app in Crystal with a nix flake that builds everything: the UI, the backend, render goldens, coverage, mutation runs, PlantUML. A full check is not small. Measured on a 14 core machine with 30 GB of memory, with every check forced to rebuild:

| component | derivations | wall time | peak memory |
|---|---|---|---|
| ui | 16 | 17 min | 14.7 GB |
| backend | 4 | 9 min | 13.7 GB |
| coverage | 5 | 9 min | 12.3 GB |
| plantuml | 17 | 7 min | 11.8 GB |

Now multiply by however many lanes finished at roughly the same time. They do finish at roughly the same time, because that is what agents do.

The first thing I learned is that the limit is memory, not cores. Full checks measured by `max-jobs`: 14 jobs took 1762 s and peaked at 28.5 GiB, 4 jobs took 1733 s and peaked at 21.1 GiB, 2 jobs took 2127 s at 16.7 GiB. Fourteen jobs bought nothing but a bigger peak. So the default became 4, and the real question became where the next 20 GiB was going to come from.

### Nix is why a build can go anywhere

Everything after this point depends on one property of nix, so it is worth saying plainly.

A nix build is a derivation: a recipe whose every input, every source, compiler, flag and dependency, is named by a hash. The output's store path is decided by those inputs before anything runs. So a derivation does not care which machine builds it. Any `x86_64-linux` machine that runs it in nix's sandbox produces the same path, and `/nix/store/…-burl-backend-spec` from the box is the same thing as `/nix/store/…-burl-backend-spec` from the laptop.

That turns "send this build somewhere else" from a deployment problem into a line of configuration. The laptop lists its builders in `nix.buildMachines`, and burl's `box up` prints the entry for the box:

```nix
nix.distributedBuilds = true;
nix.buildMachines = [{
  hostName = "buildbox";
  protocol = "ssh-ng";
  system = "x86_64-linux";
  maxJobs = 8;          # the box's vCPU count
  speedFactor = 2;
  supportedFeatures = [ "big-parallel" "benchmark" ];
}];
nix.settings.builders-use-substitutes = true;
```

When a lane runs `just check`, evaluation happens on the laptop. The laptop's nix daemon then hands each derivation to a builder over ssh, the builder runs it, and the output is copied back into the laptop's store. To the lane it looks exactly like a local build. Nothing in burl's checks knows or cares where it ran.

Two settings carry more weight than they look like:

- **`builders-use-substitutes`.** Without it the laptop uploads every input the box is missing, over my home uplink. With it the box fetches inputs from cache.nixos.org and burl's own Cachix cache itself, at AWS bandwidth. A fresh box with an empty store fills it from the caches, not from me.
- **`trusted-users` on the box.** The builder account is trusted by the box's nix daemon, so the laptop can send it paths that are not signed by a cache, such as a source tree that exists only in a lane's worktree.

The same property has a limit, and I found it the hard way. Nix can also treat the remote machine as the store itself (`store = ssh-ng://…`), so that evaluation writes there too. Under that store every derivation that evaluation instantiates is written to the remote over ssh, one round trip each. Evaluating one check's `.drvPath` took 3 seconds against the local store and 301 seconds pinned to the AWS box: about 2,085 store writes at about 0.14 s each. A pinned full check's dry-run table alone took 64 minutes. Evaluate at home, send only the builds. burl pins to a remote store only when a reservation demands it.

### The box

The first answer to "where is the next 20 GiB" was the obvious one: rent it.

The build box is an EC2 instance described in OpenTofu under `nix/buildbox`. It is a 64 GiB memory-optimized type, r7a.2xlarge first and r6i.2xlarge when there is no capacity. Those two and only those two, because the render goldens compare byte for byte only on a renderer that has been measured against every golden, and those are the two CPUs that were measured. They also share a vCPU count, which matters because nix sends the box a fixed `maxJobs` whatever type the fleet picked. On-demand rather than spot: spot was reclaimed twice in 38 minutes in the middle of a check, and a half-finished check is worth less than the discount.

The interesting part is that the box is not a server. It is a thing that exists while someone is using it, and nix is what makes that affordable.

#### What ends up on the box

Nothing is copied to the box after it starts, and nobody logs in to set it up. Everything it is arrives in two pieces: the NixOS project's own AMI, and a whole NixOS configuration rendered on my laptop and sent as user data. The image's `amazon-init` writes it to `/etc/nixos/configuration.nix` and runs `nixos-rebuild switch` at boot, against a channel pinned to one point release, so every box builds the same system.

<span class="mermaid">
flowchart TB
  subgraph laptop["My laptop: box up"]
    tfvars["tfvars<br/>types, idle minutes, ssh CIDR, budget"]
    tmpl["configuration.nix template"]
    idle["idle.sh"]
    keys["builder key, kwike client certificate"]
    render["tofu templatefile, then base64gzip"]
    tfvars --> render
    tmpl --> render
    idle -->|"embedded in a Nix string"| render
    keys --> render
  end
  subgraph aws["AWS"]
    sg["Security group<br/>ssh and kwike from one address"]
    lt["Launch template<br/>NixOS AMI, gp3 root, delete on termination<br/>shutdown behavior: terminate"]
    fleet["Instant EC2 Fleet, on-demand<br/>r7a.2xlarge, then r6i.2xlarge"]
    sg --> lt
    lt --> fleet
  end
  render -->|"user data, at most 14 KB"| lt
  subgraph box["The box, at first boot"]
    init["amazon-init<br/>nixos-rebuild switch on a pinned channel"]
    user["nixbuilder, trusted by nix"]
    nixs["nix settings and substituters<br/>cache.nixos.org, burl.cachix.org"]
    weight["nix-daemon CPUWeight 20<br/>so sshd stays responsive"]
    swap["swap at half of RAM"]
    sshd["sshd, keepalive 60 s x 3"]
    timer["idle timer, every minute"]
    kw["kwike daemon<br/>built after boot, mTLS"]
    init --> user & nixs & weight & swap & sshd & timer & kw
  end
  fleet -->|"launches one instance"| init
</span>

EC2 caps user data at 16 KB and `tofu plan` does not ask EC2, so an oversized configuration only fails at apply. The configuration goes gzipped, and a precondition refuses anything over 14 KB. A new box gets a new ssh host key, and `box up` trusts it only after matching its fingerprint against the one the box prints on its EC2 console, which arrives over the AWS API rather than the network path ssh uses.

#### Why terminating it is cheap

Here is the part that only works because of nix. Ask what is on that disk that I would miss.

- The system is a pure function of the user data and a pinned channel. The next box rebuilds the identical one.
- The store is a cache. Every path in it came from cache.nixos.org, from Cachix, or from my laptop, and is still there.
- Every output the box built was copied back to the laptop's store the moment the build finished.

So the honest answer is: a warm cache, and nothing else. That makes the cheapest possible lifecycle the right one. The box does not stop, it terminates, disk included. An idle box costs nothing, and a stopped box can never be forgotten and billed for its volume. Refilling the store from the binary caches is cheaper than keeping an EBS volume around.

The box decides for itself when it is done:

<span class="mermaid">
flowchart TD
  tick(["idle timer, every minute"]) --> probe{"A build directory in /nix/var/nix/builds,<br/>or an ssh connection on port 22?"}
  probe -->|"yes"| mark["Record now as the last busy time"] --> done(["Wait for the next tick"])
  probe -->|"no"| first{"Any last busy time?<br/>It lives in /run, cleared every boot"}
  first -->|"no, the box just booted"| mark
  first -->|"yes"| window{"Idle for 30 minutes of uptime?"}
  window -->|"not yet"| done
  window -->|"yes"| stop["Stop sshd so nothing new connects.<br/>Open sessions survive"]
  stop --> final{"Busy at the final check?"}
  final -->|"yes"| restart["Start sshd again, record busy"] --> done
  final -->|"no"| tell["Post buildbox.stopping to kwike"]
  tell --> off["systemctl poweroff"]
  off -->|"fails"| recover["Start sshd again, try next tick"] --> done
  off -->|"succeeds"| term["EC2: shutdown from inside means terminate"]
  term --> gone(["Instance and disk deleted. Billing stops."])
</span>

Every remote build, every `nix store ping` and every login is an ssh connection, so "no build and no ssh" really does mean nobody needs the box. sshd drops a client after three missed keepalives a minute apart, so a laptop that went to sleep mid-build stops holding the box up after three minutes instead of the kernel's two hours. The idle clock is uptime rather than wall time, so a clock step cannot cut the window short, and a box that just booted gets the whole window.

The next build that finds no box runs `box up`, and a fresh one answers in about 80 to 100 seconds. The box runs on a $500 AWS credit, watched by a $500 annual budget with alerts at 50, 80 and 100 percent. The budget excludes credits on purpose: spend paid from a credit reads as zero, so without that line no alert would fire until the credit was already gone.

### Hearing from the box without touching it

Once the box deleted itself on idle, I had a new problem, and it was my own fault. The fleet pane I watch all evening used to open ssh to the box every 30 seconds to read its load and memory. The box counts every ssh session as busy. So the act of watching the box kept it awake.

The fix was to make the box talk instead of being asked. It runs a [kwike](/projects/kwike/) daemon, the same append-only event log I use for [agentic workflow composition](/i-made-a-thing/kwike-llm-first-agentic-workflow-composition/), and posts three kinds of events into it:

- **`buildbox.up`**, once per boot, as soon as the daemon takes events.
- **`buildbox.stat`**, every 30 seconds. `kwike watch` runs a small stat command and stores whatever JSON it prints as the event's payload: load, memory, free store space, and one name per running build.
- **`buildbox.stopping`**, from the idle script, right before the power-off. A reader can tell a box that went down on purpose from a connection that dropped. The post is bounded to 5 seconds and a failed post is ignored, because nothing may keep the box from powering off.

The laptop holds one stream open, server-sent events over mutual TLS, and that is the whole interface:

![The box's kwike stream read with curl: buildbox.up, buildbox.stat, keepalives and buildbox.stopping](/i-made-a-thing/box-and-desk-kwike-stream.png)

*The event shapes and the request are burl's own. The values are simulated.*

<span class="mermaid">
sequenceDiagram
  participant L as Laptop: box-stream
  participant K as Box: kwike daemon
  participant S as Box: kwike watch
  participant I as Box: idle timer
  Note over L,K: The laptop's client certificate is in the user data.<br/>The box's certificate is checked against the<br/>fingerprint on its EC2 console, like its ssh key.
  K->>K: buildbox.up
  L->>K: GET /events/stream, Last-Event-ID
  K-->>L: buildbox.up
  loop every 30 s
    S->>K: buildbox.stat
    K-->>L: buildbox.stat
    L->>L: write stat.json, commit the cursor<br/>on the frame's closing blank line
  end
  K-->>L: keepalive every 25 s
  Note over L: 60 s of silence is a dead link:<br/>reconnect, resume from the cursor
  I->>K: buildbox.stopping
  K-->>L: buildbox.stopping
  I->>I: poweroff
</span>

A few details earned their place the hard way:

- **The cursor is committed only at the end of a frame**, never on its `id:` line. Committing early skips an event if the stream drops in between. A reconnect sends the cursor as `Last-Event-ID`, so a laptop that slept through an hour resumes with exactly what it missed.
- **Sixty seconds of silence is a dead link.** The box sends a keepalive every 25 seconds, so a reader that misses two gives up and reconnects. A sleeping laptop's half-open connection would otherwise hang it forever.
- **Trust runs both ways and never touches the network path.** The security group admits only my address to kwike's port, the daemon accepts only my certificate, and the box's certificate is checked against the fingerprint it prints on its console, the same trick as its ssh host key.
- **kwike is built after boot, not with the system.** If evaluating the box's configuration had to fetch kwike's source and that host was down at first boot, the box would never become a builder. As a service of its own, a failure costs the stats and nothing else, and it retries every minute.

The same stat files feed the router. When `burl-route` decides where a build goes, it reads the box's newest stat rather than asking the box.

### The desk

The box solved capacity and introduced a new feeling, which is watching a meter run while the most powerful machine in my house sits under my desk doing nothing.

That machine is my gaming desktop, and it came with a condition, written down in the repo in my own words: "I game on this too so when I am logged in don't use it."

Because builds are portable, adding it was mostly a matter of when, not how. It is a second entry in `nix.buildMachines`, tried before the box. Its builder key runs a forced command that asks logind whether anyone is logged in at the machine. If I am, it refuses and nix moves on to the box. A build already running keeps its connection and finishes: "it should finish its work and transition to aws." If the probe itself breaks, the answer is "logged in", so a broken probe costs one AWS run and never a frame drop in the middle of a game. It suspends itself when idle, wakes on LAN when a build wants it, posts its own stats to kwike with one extra field saying whether I am at it, and lends its RTX 3060 to the one bench that wants a GPU.

### The fleet at a glance

All of this lands in one pane that the coordinator session and I both watch:

![burl's fleet pane: Claude usage, the laptop's load and check queue, the live lanes, the AWS build box and the desktop builder](/i-made-a-thing/box-and-desk-fleet-pane.png)

*Drawn by burl's own pane script and its kwike stream reader, fed simulated readings. The lane names are real ones from my fleet.*

Left column, the laptop: Claude usage, its own load and memory, and the check queue. `check` is the one full check allowed to build locally. `boxcheck1` to `boxcheck4` are whole checks whose every derivation builds on the box, and the queued lines are lanes waiting for a slot, marked when they are waiting for the box. Under that, every live lane by name.

Right column, the builders, each read from its kwike stream and never over ssh: the box with its type, address and uptime, its load, memory and store, and the builds it is running right now, then the desktop with whether I am at it. The last line is the router's answer to "where would the next check go".

That one picture is most of what running a fleet feels like. The lanes on the left are the demand, the builders on the right are the supply, and my job has quietly become keeping the right column long enough.

### The router

Two remote builders and a laptop is three places a build can go, and twenty-odd agents who all want one right now. Leaving that to nix's own builder ranking was not enough, so every build goes through a wrapper, `burl-route`, and the wrapper makes the decisions.

It hands out slots per builder so several checks do not exhaust memory at once. It wakes whatever needs waking. It lets one long job reserve a builder outright:

```
burl-route reserve desktop burl-mutation 8h "#532 mutation run"
burl-route reservations
burl-route release desktop
```

Then there is the watchdog, which exists because agents are very good at waiting patiently on something that will never finish. A run whose logs have not been written for 20 minutes is killed, its whole process group, and its slot freed:

```
burl-buildslot: STALLED: no log write since 15:04 (20 min), last line: ...
```

Before that existed, a stuck build could hold a slot all night while every lane behind it politely queued.

### Measuring my own assumptions

The night that changed how I think about this was December 4th. The desktop was sitting at load 8 on 32 threads with 29 GB of memory free. All six of its build slots were held, and ten lanes were queued behind them.

Six was a number I had typed into `builders.toml` after measuring one mix of builds on one day. Nothing recorded how often that number turned work away from a machine with room to spare. I found out because I happened to look at the pane.

So now `burl-route` reports every routing decision as an OpenTelemetry span: which builder, why, and the machine's memory and load at that moment, read from its kwike stat. I wanted every tool that makes a decision to report it, "so we can measure the quality of my assumptions." The desktop's slot count is getting replaced by a budget read from those spans: take a slot only when one more build would still leave enough memory free and the load is under a ceiling, and fall back to the fixed count when the reading is stale.

That is the pattern I keep landing on in this whole agent business. The agents are non-deterministic and that is fine. Everything around them, the builds, the queue, the slots, the wake and sleep, the reasons, should be boring, measured and written down. Nix is what makes the builds that boring. It is the [deterministic box](/tech-dives/a-deterministic-box-for-non-deterministic-engines/) again, except this time the box is a literal box.

### Where this leaves me

I have a laptop for light work, a gaming desktop that moonlights as a build farm when I am not looking, and a rented box that deletes itself when it gets bored. My agents treat the three of them as one pool, and the only reason that works is that a nix build does not care where it runs.

I am already pricing more RAM. Because the honest summary of running a fleet of agents is that you stop asking how fast the model is and start asking where the next 20 GiB is coming from. Life is about finding more compute now. At least the compute goes to sleep when I do.

If you want the box without the rest of burl, I cut it out into [own-ci](https://github.com/developmeh/own-ci): the OpenTofu, the NixOS configuration, the idle script and its tests. The full version, kwike and the router included, is in burl's repo under `nix/buildbox`, `nix/deskbox` and `nix/builders`.
