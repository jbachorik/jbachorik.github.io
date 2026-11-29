---
layout: post
title: "Let the AI Probe It: Debugging a Vendor SDK Live with BTrace and MCP"
description: "An unedited Claude Code session uses the BTrace MCP server to find two planted defects inside a binary-only SDK in a running JVM, with guardrails that give the agent fewer privileges than you."
categories: [java, btrace, jvm]
tags: [btrace, mcp, ai, production-debugging]
---

<!-- Draft carved out of the original BTrace 3.0 launch post (2026-11-17). Text is verbatim; edit before publishing. -->

## Agentic investigations

I have written about [jfr-mcp](/posts/jfr-mcp-serve) before, so the shape of this will not surprise anyone. BTrace has an MCP server, and it lives in the [btraceio/agent-plugins](https://github.com/btraceio/agent-plugins) repository as the `btrace-observability` plugin:

```text
/plugin marketplace add btraceio/agent-plugins
/plugin install btrace-observability@btraceio-agent-plugins
```

The server runs through jbang and downloads the single `io.btrace:btrace` jar on first use, the masked jar earning its keep again. It exposes a deliberately short list of tools: list JVMs, deploy a oneliner or a script, read what a probe has printed, send an event, list probes, and detach, exit or stop a probe. Codex and Pi are covered by the same repository.

What makes this more than "an LLM with a shell" is the skill suite that ships with the server. There are eleven skills. One coordinates and the rest are specialists: endpoint diagnostics, latency analysis, failure analysis, oneliner triage, probe lifecycle, data safety, runtime access (SSH, Docker, Kubernetes, sidecars), startup and packaging (fat agents, distroless images), MCP operations, and a migration skill for the retired `libs` profiles. You do not pick them. You ask an incident question in operational language and the coordinator composes them.

### A session, end to end

The repository ships this as [demo 06](https://github.com/btraceio/btrace/tree/v3.0.0-RC1/demos/06-ai-assistant). Like the other demos it has a `run.sh`, which starts the target and leaves it running for you to point your own AI host at. The recording below is different from the others in this post, though. It is not a scripted replay but an unedited Claude Code session, rendered from its transcript, which is committed next to the demo. A `record-session.sh` re-records one on your machine if you want to see what your model does with the same prompt.

The target is a checkout service. Four worker threads call `checkout`, which screens each order for fraud, reserves inventory and authorizes the payment. An order the screen flags goes to a manual review queue, which is a normal business outcome, and the service code is not wrong anywhere. The fraud screen and the payment client live in a vendor SDK that is shipped as a binary only, on purpose. The service source tells the assistant what `checkout` does. It cannot tell it what happens inside `FraudScreen` or `PaymentClient`. For that it has to probe the live JVM.

<video controls muted playsinline preload="metadata" style="max-width: 100%;">
  <source src="{{ site.baseurl }}/assets/images/btrace-3-0-0/06-ai-assistant.mp4" type="video/mp4">
</video>

The session is one prompt, in the words an on-call engineer would use:

> Customers report that checkout is sometimes slow, and a lot of orders are ending up in manual review, yet there is no fraud spike and nothing in the error logs. The checkout service is running on this machine and we cannot restart it. Its source is in this directory; payments and fraud screening come from a vendor SDK we only have as lib/acme-sdk.jar. Find the root cause of both problems, down to what happens inside the SDK, and back every claim with numbers from the running service. Keep probes narrow, and leave nothing attached when you are done.

The assistant lists the JVMs, reads the service source and the permissions file, and tries the shell, which is denied because the session has none. Its first `deploy_script` fails to compile: it wrote the probe against the 2.x package name. It fixes the imports and then deploys four probes, each removed before the next. First a timing probe on `FraudScreen.screen` and `PaymentClient.authorize`. Then a short entry trace of all `com.acme.*` methods, to discover the SDK's internals. Then timing on those internals. Last, a probe on `RiskServiceException` construction together with `refreshSession` starts and slow `authorize` calls, with thread names.

Its conclusion, with the numbers the probes printed rather than numbers it imagined: `refreshSession` takes 311 to 453 ms about once a second while holding a lock, and the `authorize` calls of all four workers stall together, finishing within about 10 ms of each other, one per `checkout-0` to `checkout-3`. On the other problem, `deepScore` throws `RiskServiceException` and `screen` turns it into a hold verdict. In one window, 14 throws matched 14 holds one to one, and the throws were as fast as the successes (10 to 32 ms against 10 to 33 ms), so the "timeout" in the exception message is not a long call. It states what it inferred rather than measured (the shared lock, from the pattern; it had no lock-wait stacks), reports every probe removed, and confirms with `list_probes`. Twenty turns, about a minute of session time, both planted defects found inside a library with no source.

The wording, the probe shapes and the number of tool calls differ from run to run. That is why the demo ships with a rehearsed prompt ([PROMPTS.md](https://github.com/btraceio/btrace/blob/v3.0.0-RC1/demos/06-ai-assistant/PROMPTS.md)) and a "do not record if" list. That list is the interesting document. It is a description of what a bad investigation looks like: widening the scope to `*::*` when a class was enough, leaving a probe attached at the end, detaching where it should exit, printing argument values, stating a cause as fact that no probe showed, or answering from general knowledge without ever calling a tool.

### Guardrails

The part I consider important is that the assistant gets fewer privileges than you have, not more. The MCP tools take a PID, a probe and a port, and nothing else. There is no parameter that turns the verifier off, so the assistant cannot put a JVM into trusted mode even if it wanted to. Privileged extensions still need the operator's policy on the agent side, and probe budgets, if the operator set any, apply to the assistant's probes like anyone else's. The data-safety skill defaults to method names, durations and exception types rather than request bodies, tokens or customer data. The scope rules are explicit: an exact method in production, a bounded class or package for discovery, and a broad match only as a time-bounded escalation with a stated event rate and a rollback plan. Every deployment plan the plugin produces names a target, an output destination, an observation window and a stop condition.

Read the tool calls, not just the answer. The one thing worth saying no to is an assistant that suggests you run `btrace -u` by hand.

### Pairing it with JFR

The division of labor is the one I described in the jfr-mcp post. JFR is history: it tells you which resource, which interval and which candidate hotspot. BTrace is the present: it confirms, narrowly and live, whether that candidate is still doing what the recording suggested. When the `jfr-analyzer` plugin from the same repository is installed, a `jfr-btrace-interop` skill carries the target identity, the timestamps and the hypothesis from one workflow to the other. The rule at the end is the same as everywhere else in this post: the probe comes out when the observation window ends.
