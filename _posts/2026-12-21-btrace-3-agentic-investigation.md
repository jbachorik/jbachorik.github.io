---
layout: post
title: "Let the AI Probe It: Debugging a Vendor SDK Live with BTrace and MCP"
description: "An unedited Claude Code session uses the BTrace MCP server to find two planted defects inside a binary-only SDK in a running JVM, with guardrails that give the agent fewer privileges than you."
image: /assets/images/btrace-3-0-0/06-ai-assistant-poster.jpg
date: 2026-12-21
categories: [java, btrace, jvm]
tags: [btrace, mcp, ai, production-debugging]
series: btrace-3
---

Here is a page you do not want at 2 a.m.:

> Customers report that checkout is sometimes slow, and a lot of orders are ending up in manual review, yet there is no fraud spike and nothing in the error logs. The checkout service is running on this machine and we cannot restart it. Its source is in this directory; payments and fraud screening come from a vendor SDK we only have as lib/acme-sdk.jar. Find the root cause of both problems, down to what happens inside the SDK, and back every claim with numbers from the running service. Keep probes narrow, and leave nothing attached when you are done.

No error, no restart, and the interesting code is a jar with no source. In this post that paragraph is not a ticket. It is a prompt, given to a coding agent that has BTrace as a tool, and what follows is what the agent did with it in 67 seconds.

I have written about [jfr-mcp](/posts/jfr-mcp-serve) before, so the shape of this will not surprise anyone.

## The setup

BTrace has an MCP server, and it lives in the [btraceio/agent-plugins](https://github.com/btraceio/agent-plugins) repository as the `btrace-observability` plugin:

```text
/plugin marketplace add btraceio/agent-plugins
/plugin install btrace-observability@btraceio-agent-plugins
```

The server runs through JBang, so you need JBang and a JDK 11 or newer. It downloads the single `io.btrace:btrace` artifact on first use, so there is no separate BTrace install. It exposes a deliberately short list of tools: list JVMs, deploy a oneliner or a script, read what a probe has printed, send an event, list probes, and detach, exit or stop a probe. Codex and Pi are covered by the same repository.

What makes this more than "an LLM with a shell" is the skill suite that ships with the server. There are eleven skills. One coordinates and the rest are specialists: endpoint diagnostics, latency analysis, failure analysis, oneliner triage, probe lifecycle, data safety, runtime access (SSH, Docker, Kubernetes, sidecars), startup and packaging (fat agents, distroless images), MCP operations, and a migration skill for the retired `libs` profiles. You do not pick them. You ask an incident question in operational language and the coordinator composes them.

## A session, end to end

The repository ships this as [demo 06](https://github.com/btraceio/btrace/tree/v{{ site.btrace_version }}/demos/06-ai-assistant). It has a `run.sh`, which starts the target and leaves it running for you to point your own AI host at. The recording below is not a scripted replay. It is an unedited Claude Code session, rendered from its transcript (local paths redacted), which is committed next to the demo. A `record-session.sh` re-records one on your machine if you want to see what your model does with the same prompt.

The target is a checkout service. Four worker threads call `checkout`, which screens each order for fraud, reserves inventory and authorizes the payment. An order the screen flags goes to a manual review queue, which is a normal business outcome, and the service code is not wrong anywhere. The fraud screen and the payment client live in a vendor SDK that is shipped as a binary only, on purpose. The service source tells the assistant what `checkout` does. It cannot tell it what happens inside `FraudScreen` or `PaymentClient`. For that it has to probe the live JVM.

<video controls muted playsinline preload="metadata" poster="{{ site.baseurl }}/assets/images/btrace-3-0-0/06-ai-assistant-poster.jpg" style="max-width: 100%;">
  <source src="{{ site.baseurl }}/assets/images/btrace-3-0-0/06-ai-assistant.mp4" type="video/mp4">
</video>

The session is the one prompt at the top of this post. The assistant lists the JVMs, reads the service source and the permissions file, and tries the shell, which is denied because the session has none. Its first `deploy_script` fails to compile: it wrote the probe against the 2.x package name. It fixes the imports and then deploys four probes, each removed before the next:

1. A timing probe on the two SDK entry points, `FraudScreen.screen` and `PaymentClient.authorize`.
2. A short entry trace of all `com.acme.*` methods, about six seconds, to discover the SDK's internals.
3. Timing on those internals, with `deepScore` split into returns and throws.
4. `RiskServiceException` construction, with its message, together with `refreshSession` starts and slow `authorize` calls, both with thread names and timestamps.

### What it found

`refreshSession` takes 311 to 453 ms and runs every 0.6 to 0.8 seconds, and each time the `authorize` calls of all four workers, `checkout-0` to `checkout-3`, stall behind it and return together: the pattern of a shared lock. This is the output of the fourth probe, straight from the committed transcript: every `authorize` call over 100 ms, and the moment each `refreshSession` began.

![Timeline with one lane per checkout worker: after each refreshSession start, the authorize calls of all four workers stall and return together]({{ site.baseurl }}/assets/images/btrace-3-agentic-investigation/stalls.svg)

*Six refreshes in under four seconds. Each starts on one worker, and all four workers come back within 8 to 24 ms of each other.*

On the other problem, `deepScore` throws `RiskServiceException` and `screen` turns it into a hold verdict. In one window, 14 throws matched 14 holds one to one. And the throws were as fast as the successes, so the "timed out" in the exception message is not a long call. This is the third probe, every `deepScore` call it saw, split by how the call ended:

![Two dot plots on one axis: deepScore calls that returned took 10 to 33 ms, calls that threw RiskServiceException took 10 to 32 ms]({{ site.baseurl }}/assets/images/btrace-3-agentic-investigation/deepscore.svg)

*An exception that says "timed out", thrown by calls that took exactly as long as the ones that succeeded.*

Those are the numbers the probes printed rather than numbers it imagined. The assistant also states what it inferred rather than measured (the shared lock, from the pattern; it had no lock-wait stacks), reports every probe removed, and confirms with `list_probes`. Twenty turns, 67 seconds of session time, both planted defects found inside a library with no source.

### What a bad investigation looks like

The wording, the probe shapes and the number of tool calls differ from run to run. That is why the demo ships with a rehearsed prompt ([PROMPTS.md](https://github.com/btraceio/btrace/blob/v{{ site.btrace_version }}/demos/06-ai-assistant/PROMPTS.md)) and a "do not record if" list. That list is the interesting document. It describes the failures to watch for in any session, not just a recorded one:

- widening the scope to `*::*`, a whole package or the JVM when a class or method was enough,
- leaving a probe attached at the end,
- detaching where it should exit,
- printing argument values, order ids or amounts,
- stating a cause as fact that no probe showed,
- answering from general knowledge without ever calling a tool.

By that list the recorded take is not spotless. Its fourth probe printed the `RiskServiceException` message, and the message carries an order id. The ids in this demo are synthetic, but in a real service that line would be a finding against the session.

## Guardrails

The part I consider important is that the assistant gets fewer privileges than you have, not more.

The MCP tools take little more than a PID, a probe and a port. None of their parameters turns the verifier off, so the assistant cannot put a JVM into trusted mode even if it wanted to. Privileged extensions still need the operator's policy on the agent side, and [probe budgets](/posts/btrace-3-production-attach), if the operator set any, apply to the assistant's probes like anyone else's.

The data-safety skill defaults to method names, durations and exception types rather than request bodies, tokens or customer data. The scope rules are explicit: an exact method in production, a bounded class or package for discovery, and a broad match only as a time-bounded escalation with a stated event rate and a rollback plan. The skills require every deployment plan to name a target, an output destination, an observation window, a stop condition and an owner. Nothing enforces that; the recorded session deployed without stating one.

Read the tool calls, not just the answer. One thing to refuse outright is an assistant that suggests you run `btrace -u` by hand.

## Pairing it with JFR

The division of labor is the one I described in the jfr-mcp post. JFR is history: it tells you which resource, which interval and which candidate hotspot. BTrace is the present: it confirms, narrowly and live, whether that candidate is still doing what the recording suggested.

When the `jfr-analyzer` plugin from the same repository is installed, a `jfr-btrace-interop` skill carries the target identity, the timestamps and the hypothesis from one workflow to the other. The rule at the end is the same as for a human: the probe comes out when the observation window ends.

## Try it

```sh
git clone --branch v{{ site.btrace_version }} https://github.com/btraceio/btrace.git
cd btrace
./gradlew :btrace-dist:build        # the demos run the distribution built here
export JAVA_HOME=/path/to/jdk-11-or-newer
demos/06-ai-assistant/run.sh
```

That leaves the checkout service running. Install the plugin in your AI host, paste the prompt from the top of this post, and compare what you get with the transcript in the demo directory. The walkthrough is [tutorial 05](https://github.com/btraceio/btrace/blob/v{{ site.btrace_version }}/docs/tutorials/05-mcp-server.md).
