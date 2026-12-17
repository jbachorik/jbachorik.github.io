---
layout: post
title: "BTrace 3.0.0 Is Out"
description: "BTrace 3.0.0, the first major release since 2.2.6: one-line probes for live JVMs, a single jar, authenticated production attach with probe budgets, extensions with permissions, and an MCP server. Apache 2.0, Java 8 to 27."
image: /assets/images/btrace-3-0-0/og.png
date: 2026-12-16
categories: [java, btrace, jvm, observability]
tags: [btrace, jvm, dynamic-tracing, release]
series: btrace-3
---

BTrace 3.0.0 is released. It is the first major release since 2.2.6 in November 2024, and the final version of what went out as two release candidates over the last month.

If you have not met BTrace: it attaches to a running JVM, weaves a small, verified probe into the methods you ask about, and takes it out again when you are done. No restart, no redeploy. In 3.0 the probe can be one line:

```sh
jbang io.btrace:btrace:3.0.0 -n 'OrderService::* @return if duration>200ms { print method, duration }' '~OrderServiceApp'
```

That prints every method of `OrderService`, the class in the repository's first demo, that takes longer than 200 ms, in whichever running JVM has `OrderServiceApp` on its command line. When you exit the client, the probe is removed and the original bytecode is restored.

<video controls muted playsinline preload="metadata" poster="{{ site.baseurl }}/assets/images/btrace-3-0-0/01-oneliner-poster.jpg" style="max-width: 100%;">
  <source src="{{ site.baseurl }}/assets/images/btrace-3-0-0/01-oneliner.mp4" type="video/mp4">
</video>

The longer introduction, written for the first release candidate, is [BTrace 3.0: Trace a Running JVM in One Line](/posts/btrace-3-0-0). Everything in it applies to 3.0.0, except its install notes: SDKMAN and the `btrace@btraceio` alias now give you 3.0.0. Read `3.0.0` wherever it says `3.0.0-RC1`.

## What is in 3.0

- **One-line probes.** `btrace -n` takes a class pattern, a method pattern, a location, an optional filter and a few actions, and deploys them as an ordinary, verified probe.
- **One jar.** `btrace.jar` is the agent, the client and the launcher, which is what makes `jbang io.btrace:btrace:3.0.0` work with nothing installed.
- **Safe to point at production.** A JVM started with `-javaagent:btrace.jar=port=0` accepts only authenticated clients on loopback, `btrace doctor` checks a target without loading anything into it, and whoever launches the JVM can set probe budgets that a client cannot raise.
- **Extensions with permissions.** Metrics with HdrHistogram, StatsD, OpenTelemetry export, runtime contracts, and LLM, RAG and GPU inference tracing, each isolated from the application and allowed or refused by the operator of the target JVM.
- **An MCP server.** The `btrace-observability` plugin in [btraceio/agent-plugins](https://github.com/btraceio/agent-plugins) lets a coding agent run probes, with fewer privileges than you have.
- **A new home and license.** `io.btrace` instead of `org.openjdk.btrace`, and Apache 2.0 instead of GPLv2 with the Classpath Exception.
- **Newer JDKs without waiting for ASM.** Class files newer than Java 27 are instrumented through the JDK's own ClassFile API.

Most of these get a post of their own in this series over the next two weeks; the list of parts is at the end of this post.

## Since the release candidates

The script API, the CLI, the agent arguments, the wire protocol and the libraries in `btrace.jar` are the same as in RC1. What changed since RC2:

- **The bundled extensions load on Windows.** The single jar from Maven Central and JBang skipped every embedded extension on Windows with an `Illegal char <:>` warning.
- **Script argument values are inserted literally.** A `\` or `$` in a script argument was read as regex replacement syntax, so `m=com\.foo` quietly became `com.foo`.
- **`scriptOutputFile` expands system properties literally**, so on Windows `${user.home}` keeps its backslashes; RC2 dropped them.
- **The ClassFile API backend can be selected explicitly.** `-Dbtrace.instr.backend=classfile` uses it on JDK 24+ for every class from Java 7 on, for anyone who wants to try it on current JDKs.
- **`NEWARRAY` probes match arrays of arrays.** A probe on `new int[2][]` never fired.

If you only tried RC1, RC2 also made the DEB and RPM packages contain the whole distribution, and logs a skipped `@OnLowMemory` handler instead of dropping it silently. The full list is in the [release notes](https://github.com/btraceio/btrace/releases/tag/v3.0.0).

## Install

```sh
sdk install btrace                                      # SDKMAN
jbang io.btrace:btrace:3.0.0 <PID> Probe.java           # JBang, nothing installed
jbang btrace@btraceio <PID> Probe.java                  # JBang alias
docker pull ghcr.io/btraceio/btrace:3.0.0               # container image, to copy the distribution from
curl -LO https://github.com/btraceio/btrace/releases/download/v3.0.0/btrace-v3.0.0-bin.tar.gz
```

The release page also has a ZIP, a DEB and an RPM. Maven: `io.btrace:btrace:3.0.0`. Gradle plugins: `io.btrace.extension` and `io.btrace.fat-agent`.

## Coming from 2.x

Compiled 2.x probes keep working without a change: the agent rewrites the old package references when it loads them. Script sources need `org.openjdk.btrace` renamed to `io.btrace`, and [a script](https://github.com/btraceio/btrace/blob/v3.0.0/scripts/migrate-btrace-script.sh) does that in bulk. The three jars are now one. The `libs=` profiles and the `Aggregations` API are gone, replaced by extensions. The [migration guide](https://github.com/btraceio/btrace/blob/v3.0.0/docs/Migration-2.x-to-3.0.md) has the full list, and the last post of this series walks through it.

## Tell me what breaks

If 3.0.0 breaks for you, [file an issue](https://github.com/btraceio/btrace/issues/new). If it tells you something you did not know about your own service, [star the repository](https://github.com/btraceio/btrace) so the next person finds it.
