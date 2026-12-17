---
layout: post
title: "Inside BTrace 3.0: One Masked Jar, a Fat Agent, Two Bytecode Backends"
description: "How BTrace 3.0 ships as one jar invisible to the traced application, builds single-jar agents for Spark and distroless, escapes the ASM ceiling with the ClassFile API, and replaced Java serialization."
date: 2026-12-28
categories: [java, btrace, jvm]
tags: [btrace, bytecode, classfile-api, jvm]
series: btrace-3
---

You do not need anything in this post to use BTrace 3.0. It is for the people who read that `btrace.jar` is the agent, the client and the launcher in the [release announcement](/posts/btrace-3-0-0-released) and wanted to know how that does not end badly, and for the ones who have had to explain to someone why a shiny new JDK broke their tracing tool.

Four parts: how one jar stays invisible to the application it is loaded into, how the same trick builds a single-jar agent for places with no filesystem to speak of, how BTrace stopped waiting for ASM, and what replaced Java serialization on the wire.

## One jar

The three-jar layout is gone. `btrace.jar` is the agent, the client and the launcher at once. Its manifest declares `io.btrace.boot.Loader` as `Premain-Class`, `Agent-Class` and `Main-Class`.

The obvious way to get there would be to dump everything into one jar and put the whole jar on the boot class path. That would push about 2,200 classes (ASM, the compiler, the instrumentation engine, the client) into the bootstrap classloader of every application BTrace touches. Namespace pollution, ASM version conflicts with the application, memory spent for nothing.

Instead, the jar uses *classdata masking*, a trick I borrowed from the [dd-trace-java](https://github.com/DataDog/dd-trace-java) agent, which has shipped one jar with hidden class data for years. Only the small API surface (about 200 classes) is stored as regular `.class` files and is visible to the bootstrap loader. Everything else (almost 2,000 classes) is stored under `META-INF/btrace/` with a `.classdata` extension. The JVM does not consider those to be classes at all, so the application never sees them. A tiny `MaskedClassLoader` loads them on demand when the agent or the client needs them. Same 3.9 MB jar, two very different views of its contents.

![The class entries of the published jar: 257 regular class files visible to the bootstrap class loader, 1,970 masked under META-INF/btrace, 275 masked in eight bundled extensions]({{ site.baseurl }}/assets/images/btrace-3-under-the-hood/masked-jar.svg)

*This is the jar that goes to Maven Central: `btrace.jar` plus the eight bundled extensions, 4.4 MB in all. Its 257 visible files are the 202 of the engine's own API and the API classes of those extensions, more on them below.*

The details, including why the old three-jar layout broke jbang and Maven, are in the [Masked JAR Architecture](https://github.com/btraceio/btrace/blob/v{{ site.btrace_version }}/docs/architecture/MaskedJarArchitecture.md) document.

The practical upshot: `jbang io.btrace:btrace:{{ site.btrace_version }} <pid> script.java` works, and `docker pull ghcr.io/btraceio/btrace:{{ site.btrace_version }}` gets you an image (Debian, `-alpine` and `-distroless` variants, all on JDK 21) you can copy the distribution out of as a layer. Pin the version tag in anything you build more than once. The `latest` tags move with every release, including the next major one.

## One jar, part two: the fat agent

Extensions on disk are fine on a laptop. They are not fine on a Spark executor, a Hadoop node, or a distroless container. There is no `$BTRACE_HOME` there, no `extensions/` directory, no shared filesystem, and nobody who wants to copy anything anywhere. Those environments can cope with exactly one thing: a `-javaagent` jar.

So 3.0 ships a Gradle plugin, `io.btrace.fat-agent`, that builds that one jar:

```groovy
plugins {
    id 'io.btrace.fat-agent' version '{{ site.btrace_version }}'
}

btraceFatAgent {
    baseName = 'demo-btrace-agent'
    btraceVersion = '{{ site.btrace_version }}'

    embedExtensions {
        file('btrace-metrics.zip')       // an extension package
        project(':my-custom-extension')  // or a subproject in the same build
        maven('com.acme:acme-ext:1.2:extension@zip')   // or a package published to Maven
    }
}
```

`./gradlew fatAgentJar` stages the masked BTrace engine, then every extension you listed, and writes a jar whose manifest still says `Premain-Class: io.btrace.boot.Loader`. It attaches like plain `btrace.jar`.

### How extensions go in

It is the classdata masking trick again, applied one level up. An extension's API classes, the interfaces a probe links against, are copied into the jar as regular `.class` files, so the bootstrap loader sees them. The implementation classes are renamed to `.classdata` and filed under the extension's own directory, `META-INF/btrace-extensions/btrace-metrics/io/btrace/metrics/MetricsServiceImpl.classdata` for example. The JVM ignores them. Each extension gets its own small classloader that resolves class names only below that prefix.

That per-extension prefix is not decoration. It is what lets two extensions each ship a `com.example.Helper` without one silently running the other's bytecode. Each embedded extension also gets a `META-INF/btrace-extensions/<id>/extension.properties`, and the manifest carries a `BTrace-Embedded-Extensions` list that the agent reads at startup instead of scanning a directory. Same isolation as an installed extension, with the directory folded into the jar.

Two details I like.

First, the published `io.btrace:btrace` artifact *is* a fat agent. It is built by this same plugin and already embeds the eight bundled extensions, which is why jbang users get `MetricsService` without installing anything, and why the figure above has a third segment. Your own `embedExtensions` entries are deduplicated by id against that list, so the plugin is really for adding what the engine does not carry: your own extension, or a third-party one.

Second, embedding does not launder permissions. The plugin reads `BTrace-Extension-Permissions` from the extension's API jar manifest, refuses to build if the attribute is missing rather than defaulting to "no permissions", and copies it into the embedded metadata. At runtime the embedded extension goes through the same privileged gate as a filesystem one, the one described in the [extensions post](/posts/btrace-3-extensions), so the deploy line still has to say what is allowed:

```sh
java -javaagent:demo-btrace-agent.jar=allowExtensions=btrace-metrics MyApp
```

### Baking probes in

You can also bake probes in. A `bundledProbes { }` block points at a directory of compiled probe classes (the output of `btracec`, in its package tree) and names the ones to embed by their binary name:

```groovy
btraceFatAgent {
    bundledProbes {
        from layout.buildDirectory.dir('compiled-probes').get().asFile
        include 'com.example.OrderStartupProbe'
    }
}
```

The class ends up at `META-INF/btrace-probes/com/example/OrderStartupProbe.class`. An agent argument selects which embedded probe starts with the JVM:

```sh
java -javaagent:demo-btrace-agent.jar=probes=com.example.OrderStartupProbe,output=stdout MyApp
```

Probe names are exact binary names. A name that is not in the jar fails startup loudly rather than being ignored, which also keeps `probes=` from reaching outside the `META-INF/btrace-probes/` namespace.

For a Spark job that means one jar in `spark.executor.extraJavaOptions`, with the extension and the startup probe inside it, and nothing else to distribute. The full walkthrough, including what the staged jar looks like when you `unzip -l` it, is [tutorial 08](https://github.com/btraceio/btrace/blob/v{{ site.btrace_version }}/docs/tutorials/08-fat-agent.md).

## The ASM ceiling

BTrace's instrumentation engine is built on ASM. ASM only parses class files up to the major version it knows about and throws on anything newer. Every JDK release therefore meant: wait for ASM, bump ASM, re-validate the generated bytecode, release. Six months later, repeat.

BTrace 3.0 keeps ASM as the default backend, with a *validated* ceiling of class file version 71 (Java 27). That number is raised deliberately, after the instrumentation output has been checked on a new class file version, not automatically with every ASM dependency update.

By default, anything above the ceiling is routed to a second backend built on the JDK's own [ClassFile API](https://openjdk.org/jeps/484) (`java.lang.classfile`, final since JDK 24). The JDK always understands the class file format it ships with, so this backend is forward-compatible by construction. Today that means JDK 28 early-access builds (class file version 72) get instrumented without BTrace knowing anything about them in advance.

![Number line of class file versions: 52 (Java 8) through 71 (Java 27) go to the ASM backend, 72 (Java 28 early access) and newer go to the ClassFile API backend]({{ site.baseurl }}/assets/images/btrace-3-under-the-hood/backend-selection.svg)

By default the selection has three cases:

- **Class file version 71 or below** goes to ASM.
- **Anything newer** goes to the ClassFile API backend. It is compiled against Java 24 and loaded reflectively and lazily, the first time such a class arrives, so the rest of the agent stays Java 8 compatible and the jar is not even a multi-release jar.
- **If that load fails**, the class stays uninstrumented and the attached client is told so, as `[BTRACE WARN] Could not instrument <class>` with the real cause. Handing the class to ASM instead would only have produced ASM's "unsupported class file version" and hidden the reason.

Every probe kind works on the new backend, but it is not yet a drop-in twin of ASM. A parity test runs each instrumentor test trace through both backends and compares what fires: 191 of 209 behave the same. The known differences are all listed. Handlers that return a value leave the class uninstrumented. Methods matched by annotation are not matched. `@ProbeMethodName(fqn = true)` gets the simple name. Several handlers at one point fire in declaration order rather than in reverse. And it instruments the default and static methods of interfaces, which ASM never touches. Since 3.0.0 you can also send every class to it on JDK 24+ with `-Dbtrace.instr.backend=classfile`, if you want to try it on a current JDK. The [backend document](https://github.com/btraceio/btrace/blob/v{{ site.btrace_version }}/docs/architecture/InstrumentationBackends.md) has the details.

## Wire protocol

Nobody will notice this one, which is the point. The client and the agent used to talk Java serialization. 3.0 defaults to a binary [V2 protocol](https://github.com/btraceio/btrace/blob/v{{ site.btrace_version }}/docs/architecture/Version2ProtocolArchitecture.md). Its design estimate is 3-6x faster command serialization, not re-measured for 3.0. Messages come out about the same size as before, except text over 1 KB, which is now compressed.

Every connection starts with a negotiation. The receiving side looks for the `BTR2` magic prefix and falls back to V1 if it is missing, so a 2.x client talks to a 3.0 agent and vice versa on dynamic attach, with no configuration.

V1 itself is no longer the V1 you remember. Its payloads are encoded type by type rather than as serialized objects, and the stream that carries them accepts only an allow-list of BTrace command classes. That closes the deserialization hole an unauthenticated peer on port 2020 used to have. On a target JVM where every client is 3.0, `-Dbtrace.comm.allowV1=false` makes the agent refuse V1 altogether.

The one wrinkle: a 3.0 client connecting to a 2.x agent waits for a V2 reply that never comes before falling back, which costs about 5 seconds on the first connect. If you know the agent is 2.x, `-Dbtrace.comm.protocol=v1` on the client skips the wait (through `JAVA_TOOL_OPTIONS`, since the launcher hands its own arguments to the client).

V2 sessions also notice when the other side goes quiet. The client sends a heartbeat once the deploy is confirmed, and an agent that misses enough of them closes the connection. The probe keeps running and becomes detached, exactly as if the client had closed its socket, so `btrace -lp` finds it and `btrace -r` resumes it. TCP keepalive backs this up for V1 sessions, where no heartbeat exists.

## What these have in common

None of the four is a feature you would list on a slide. Each one removed a reason BTrace could not go somewhere: into jbang and Maven Central, onto a Spark executor, onto a JDK that shipped last week, past a deserialization format nobody should still be speaking. The features in the rest of this series sit on top of them.
