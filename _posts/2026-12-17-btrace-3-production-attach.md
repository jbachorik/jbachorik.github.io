---
layout: post
title: "Attaching to a Production JVM Without Sweating"
description: "BTrace 3.0 prepared mode, btrace doctor, probe budgets the client cannot raise, and clean removal: what makes dynamic tracing safe to run against production."
image: /assets/images/btrace-3-0-0/07-production-safe-attach-poster.jpg
date: 2026-12-17
categories: [java, btrace, jvm]
tags: [btrace, production-debugging, security, jvm]
series: btrace-3
---

"Attach an agent to the production JVM" is a sentence that should make you nervous. The [launch post](/posts/btrace-3-0-0) spent four bullet points on why BTrace 3.0 is safe to point at production. This is the long version, and it answers four questions in the order you would ask them at 2 a.m.:

1. Who is allowed to attach to this JVM?
2. Can I find out whether it will work without touching anything?
3. How much is a probe allowed to cost once it is in?
4. What is left behind when I leave?

## Who is allowed to attach

The 2.x situation was this: a JVM started with `-javaagent:btrace-agent.jar` opened port 2020 and accepted a probe from anyone who could reach it. Dynamic attach itself was gated by the operating system (same user, same host), but either way the agent then listened on port 2020, on every interface, with no authentication.

In 3.0, *prepared mode* is an agent started at launch with no script, waiting for a client:

```sh
java -javaagent:/path/to/btrace.jar=port=0 MyApp
```

Three things happen. The agent binds a loopback address only. It generates an owner-protected token file. And it publishes the address, the port and the token file path as JVM properties, which a 3.0 client reads through the Attach API before it authenticates. The token never shows up as a process argument or a system property. `port=0` lets the OS pick a free port, so there is nothing to collide with.

![Sequence diagram: at launch the agent binds loopback, writes an owner-only token file and publishes address, port and token path as JVM properties; at attach the client reads the properties through the Attach API, reads the token and presents it on the loopback connection]({{ site.baseurl }}/assets/images/btrace-3-production-attach/prepared-attach.svg)

From the client's side none of this is visible. You attach with no flags, by PID, by main class name, or by a `'~<regex>'` on the command line, and the client finds the endpoint and the token on its own:

```sh
btrace '~MyApp' Probe.java
```

There is a `bindAddress=` option, but it exists to pick the loopback family, `127.0.0.1` or `::1`. Give it a wildcard or a non-loopback address and the agent rejects it, logs one line naming the option, and starts without a command server while the application runs on. A plain `-javaagent:btrace.jar` without `port=` is the same authenticated endpoint on the old port 2020. A 2.x client cannot talk to a 3.0 prepared endpoint. That is the point.

## Ask the doctor first

The second question has its own command:

```
$ btrace doctor 9116
BTrace doctor for PID 9116
Status: READY (exit 0)
Target JDK: 26.0.2.1 (Eclipse Adoptium)
Attach API: available
Target attach: accessible
Dynamic agent loading: not tested (doctor never loads an agent)
BTrace endpoint: ready at 127.0.0.1:50062
Authentication: required; credential file readable
Detail: A BTrace control endpoint is ready.
Observation: doctor did not inspect the target VM flag state.
Actions: read target system properties and detached; no agent load or BTrace command connection was attempted.
```

Doctor reads the published properties through the Attach API, checks that the token file is readable, and detaches. In the diagram above it stops before step 6. It never loads an agent and never opens the command socket. It is read-only, so it is safe to run against the JVM you are not supposed to touch; the one thing it does to the target is answer an attach request.

The exit codes are stable (`0` ready, `2` preparation required, `3` inaccessible, `4` an unexpected failure or a bad invocation), so a deployment script can gate on the result, and `btrace doctor <PID> --json` prints the same report as JSON for anything that would rather parse than grep. When the answer is "not ready", doctor says what to change on the *next* deployment rather than leaving you to guess. This is the same command against a JVM that was started without the agent, shortened to the lines that differ:

```
Status: PREPARATION_REQUIRED (exit 2)
...
BTrace endpoint: not ready
Detail: No BTrace control endpoint is published.
Remediation:
- Relaunch with -XX:+EnableDynamicAgentLoading before using dynamic attach.
- Relaunch with -javaagent:/path/to/btrace.jar=port=0 for reviewed prepared mode.
```

## Budgets the client cannot raise

Authentication decides who may attach. It says nothing about how much a probe may cost once it is in. For that, 3.0 adds probe budgets, set by whoever launches the JVM:

```sh
java -javaagent:/path/to/btrace.jar=port=0,probeMaxRate=10000,probeTtl=600 MyApp
```

`probeMaxRate` is the most hits per second a probe's handlers on application code may reach. It does not throttle: a probe that goes over is removed. `probeTtl` caps how long a probe stays installed. Both can also be set as system properties (`-Dio.btrace.probeMaxRate`, `-Dio.btrace.probeTtl`), and the smaller value wins. A client that attaches later cannot set or raise them.

The agent checks once a second, and a probe over budget is switched off and removed. Here is a probe on a method that runs well over a hundred million times a second, deployed into a JVM with the budget above. It lasts about a second. The client prints the reason and exits with code `5`:

```
$ btrace 7036 HotPathProbe.java
[main] INFO io.btrace.client.Client - Successfully started BTrace probe: HotPathProbe.java
BTrace: probe HotPathProbe removed: 115134852 hits/s exceeded probeMaxRate=10000
```

The same line lands in the target JVM's log, which is the only record when the probe was running detached:

```
[BTrace Budget Exit] WARN io.btrace.agent.Client - BTrace: probe HotPathProbe removed: 115134852 hits/s exceeded probeMaxRate=10000
```

One consequence worth spelling out: while a budget is set, a client asking for trusted mode (`btrace -u`) is refused, unless the operator put `trusted=true` in the launch-time agent arguments. An unverified probe is arbitrary code, and arbitrary code is exactly what a budget cannot contain.

## Leaving without a trace

Attaching is only half of the production story. The other half is what happens when you leave. Anyone who has run a Java agent in production has met the variant that cannot be removed. The bytecode stays patched, a stub keeps getting called on every invocation, and the only way back to the original performance is a restart, which is exactly what you attached an agent to avoid. For a tool meant to be attached for ten minutes and then forgotten, that is disqualifying.

Here is the whole cycle on a deliberately unfair target: a single thread calling one cheap method in a tight loop, reporting its own throughput every two seconds. Watch the number drop when the probe lands, and come back after the client exits.

<video controls muted playsinline preload="metadata" poster="{{ site.baseurl }}/assets/images/btrace-3-0-0/07-production-safe-attach-poster.jpg" style="max-width: 100%;">
  <source src="{{ site.baseurl }}/assets/images/btrace-3-0-0/07-production-safe-attach.mp4" type="video/mp4">
</video>

The same cycle as a chart, from a separate run of the same application:

![Line chart: about 529 million calls per second before the probe, about 201 million with an empty handler attached, about 531 million again within four seconds of the client exiting]({{ site.baseurl }}/assets/images/btrace-3-production-attach/throughput.svg)

*JDK 26 on Windows 11, x64. The app prints one number every two seconds; the first, warm-up window is left out.*

Two mechanisms make the recovery work. Probe handlers in 3.0 are dispatched through `invokedynamic` call sites, and when the client exits those call sites become no-ops. At the same time the agent retransforms the instrumented classes back to their original bytecode. The first covers the window in which the old bytecode is still executing. The second removes it.

The drop itself is the worst case on purpose. The probe handler is empty, so what you see is the cost of the injected call itself, not of any handler work, on a method invoked hundreds of millions of times per second. A real production method is called orders of magnitude less often, and a probe on it costs correspondingly less.

An agent you cannot remove is a liability. This one leaves.

## Try it on something that is not production

Everything above except the budget is [demo 07](https://github.com/btraceio/btrace/tree/v{{ site.btrace_version }}/demos/07-production-safe-attach), and its `run.sh` plays the whole scenario. By hand it is three terminals:

```sh
java -javaagent:$BTRACE_HOME/libs/btrace.jar=port=0 HotLoopApp.java
btrace doctor <PID>
btrace '~HotLoopApp' HotPathProbe.java
```

The guided version, with a probe getting evicted by its budget at the end, is [tutorial 12](https://github.com/btraceio/btrace/blob/v{{ site.btrace_version }}/docs/tutorials/12-production-safe-attach.md).
