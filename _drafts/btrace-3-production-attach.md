---
layout: post
title: "Attaching to a Production JVM Without Sweating"
description: "BTrace 3.0 prepared mode, btrace doctor, probe budgets the client cannot raise, and clean removal: what makes dynamic tracing safe to run against production."
categories: [java, btrace, jvm]
tags: [btrace, production-debugging, security, jvm]
---

<!-- Draft carved out of the original BTrace 3.0 launch post (2026-11-17). Text is verbatim; edit before publishing. -->

## Attaching to production without sweating

The 2.x situation was this: a JVM started with `-javaagent:btrace-agent.jar` opened port 2020 and accepted a probe from anyone who could reach it. Dynamic attach was gated by the operating system (same user, same host). The prepared endpoint was gated by nothing.

In 3.0, *prepared mode* is an agent started at launch with no script, waiting for a client:

```sh
java -javaagent:/path/to/btrace.jar=port=0 MyApp
```

Three things happen. The agent binds a loopback address only. It generates an owner-protected token file. And it publishes the address, the port and the token file path as JVM properties, which a 3.0 client reads through the Attach API before it authenticates. The token never shows up as a process argument or a system property. `port=0` lets the OS pick a free port, so there is nothing to collide with.

There is a `bindAddress=` option, but it exists to pick the loopback family, `127.0.0.1` or `::1`. Give it a wildcard or a non-loopback address and the agent rejects it, logs one line naming the option, and starts without a command server while the application runs on. A 2.x client cannot talk to a 3.0 prepared endpoint. That is the point.

### Ask the doctor first

The other half of this is `btrace doctor`:

```
$ btrace doctor <PID>
BTrace doctor for PID 89156
Status: READY (exit 0)
Target JDK: 17.0.12 (Oracle Corporation)
Attach API: available
Target attach: accessible
Dynamic agent loading: not tested (doctor never loads an agent)
BTrace endpoint: ready at 127.0.0.1:58360
Authentication: required; credential file readable
Actions: read target system properties and detached; no agent load or BTrace command connection was attempted.
```

Doctor reads the published properties through the Attach API and detaches. It never loads an agent and never opens the command socket, which makes it safe to run against anything, including the JVM you are not supposed to touch. The exit codes are stable (`0` ready, `2` preparation required, `3` inaccessible), so a deployment script can gate on the result, and `btrace doctor <PID> --json` prints the same report as JSON for anything that would rather parse than grep. When the answer is "not ready", doctor says what to change on the *next* deployment rather than leaving you to guess.

### Budgets the client cannot raise

Authentication decides who may attach. It says nothing about how much a probe may cost once it is in. For that, 3.0 adds probe budgets, set by whoever launches the JVM:

```sh
java -javaagent:/path/to/btrace.jar=port=0,probeMaxRate=10000,probeTtl=600 MyApp
```

`probeMaxRate` caps how many times per second a probe's handlers on application code may fire. `probeTtl` caps how long a probe stays installed. Both can also be set as system properties (`-Dio.btrace.probeMaxRate`, `-Dio.btrace.probeTtl`), and the smaller value wins. A client that attaches later cannot set or raise them. The agent checks once a second, and a probe over budget is switched off and removed. The client exits with code `5` and the reason:

```
BTrace: probe HotPathProbe removed: 23478274 hits/s exceeded probeMaxRate=10000
```

The same line lands in the target JVM's log, which is the only record when the probe was running detached. One consequence worth spelling out: while a budget is set, trusted mode is refused. An unverified probe is arbitrary code, and arbitrary code is exactly what a budget cannot contain. The hands-on version of all of this, prepared mode, doctor, attach with no flags, and a probe getting evicted by its budget, is [tutorial 12](https://github.com/btraceio/btrace/blob/v3.0.0-RC1/docs/tutorials/12-production-safe-attach.md).

## Leaving without a trace

Attaching is only half of the production story. The other half is what happens when you leave. Anyone who has run a Java agent in production has met the variant that cannot be removed. The bytecode stays patched, a stub keeps getting called on every invocation, and the only way back to the original performance is a restart, which is exactly what you attached an agent to avoid. For a tool meant to be attached for ten minutes and then forgotten, that is disqualifying.

Here is the whole cycle on a deliberately unfair target: a single thread calling one cheap method in a tight loop, reporting its own throughput every two seconds. Watch the number drop when the probe lands, and come back after the client exits.

<video controls muted playsinline preload="metadata" style="max-width: 100%;">
  <source src="{{ site.baseurl }}/assets/images/btrace-3-0-0/07-production-safe-attach.mp4" type="video/mp4">
</video>

Two mechanisms make the recovery work. Probe handlers in 3.0 are dispatched through `invokedynamic` call sites, and when the client exits those call sites become no-ops. At the same time the agent retransforms the instrumented classes back to their original bytecode. The first covers the window in which the old bytecode is still executing. The second removes it. The drop itself is the worst case on purpose: the probe handler is empty, so everything you see is call-site dispatch on a method invoked tens of millions of times per second. A real production method is called orders of magnitude less often. An agent you cannot remove is a liability. This one leaves.
