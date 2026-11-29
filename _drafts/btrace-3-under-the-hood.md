---
layout: post
title: "Inside BTrace 3.0: One Masked Jar, a Fat Agent, Two Bytecode Backends"
description: "How BTrace 3.0 ships as one jar invisible to the traced application, builds single-jar agents for Spark and distroless, escapes the ASM ceiling with the ClassFile API, and replaced Java serialization."
categories: [java, btrace, jvm]
tags: [btrace, bytecode, classfile-api, jvm]
---

<!-- Draft carved out of the original BTrace 3.0 launch post (2026-11-17). Text is verbatim; edit before publishing. -->

## One jar

The three-jar layout is gone. `btrace.jar` is the agent, the client and the launcher at once. Its manifest declares `io.btrace.boot.Loader` as `Premain-Class`, `Agent-Class` and `Main-Class`.

The obvious way to get there would be to dump everything into one jar and put the whole jar on the boot class path. That would push about two thousand classes (ASM, the compiler, the instrumentation engine, the client) into the bootstrap classloader of every application BTrace touches. Namespace pollution, ASM version conflicts with the application, memory spent for nothing.

Instead, the jar uses *classdata masking*, a trick I borrowed from the [dd-trace-java](https://github.com/DataDog/dd-trace-java) agent, which has shipped one jar with hidden class data for years. Only the small API surface (about 200 classes) is stored as regular `.class` files and is visible to the bootstrap loader. Everything else (about 1900 classes) is stored under `META-INF/btrace/` with a `.classdata` extension. The JVM does not consider those to be classes at all, so the application never sees them. A tiny `MaskedClassLoader` loads them on demand when the agent or the client needs them. Same 3.8 MB jar, two very different views of its contents. The details, including why this was the thing that made jbang work at all, are in the [Masked JAR Architecture](https://github.com/btraceio/btrace/blob/v3.0.0-RC1/docs/architecture/MaskedJarArchitecture.md) document.

The practical upshot: `jbang io.btrace:btrace:3.0.0-RC1 <pid> script.java` works, and `docker pull ghcr.io/btraceio/btrace:3.0.0-RC1` gets you an image (Debian, `-alpine` and `-distroless` variants, all on JDK 21) you can copy the distribution out of as a layer. Pin the version tag in anything you build more than once. The `latest` tags do not exist yet. They first appear with 3.0.0, and from then on they move with every release, including the next major one.

## One jar, part two: the fat agent

Extensions on disk are fine on a laptop. They are not fine on a Spark executor, a Hadoop node, or a distroless container. There is no `$BTRACE_HOME` there, no `extensions/` directory, no shared filesystem, and nobody who wants to copy anything anywhere. Those environments can cope with exactly one thing: a `-javaagent` jar.

So 3.0 ships a Gradle plugin, `io.btrace.fat-agent`, that builds that one jar:

```groovy
plugins {
    id 'io.btrace.fat-agent' version '3.0.0'
}

btraceFatAgent {
    baseName = 'demo-btrace-agent'
    btraceVersion = '3.0.0'

    embedExtensions {
        file('btrace-metrics.zip')       // an extension package
        project(':my-custom-extension')  // or a subproject in the same build
        maven('com.acme:acme-ext:1.2')   // or published Maven coordinates
    }
}
```

`./gradlew fatAgentJar` stages the masked BTrace engine, then every extension you listed, and writes a jar whose manifest still says `Premain-Class: io.btrace.boot.Loader`. It attaches like plain `btrace.jar`.

One caveat for the RC. The `io.btrace.fat-agent` and `io.btrace.extension` plugin ids are published to the Gradle Plugin Portal only with the final release, so the build above resolves once 3.0.0 is out. With RC1 you can already use the result: the `io.btrace:btrace:3.0.0-RC1` artifact on Maven Central is itself a fat agent, as described below.

How the extensions go in is the classdata masking trick again, applied one level up. An extension's API classes, the interfaces a probe links against, are copied into the jar as regular `.class` files, so the bootstrap loader sees them. The implementation classes are renamed to `.classdata` and filed under the extension's own directory, `META-INF/btrace-extensions/btrace-metrics/io/btrace/metrics/MetricsServiceImpl.classdata` for example. The JVM ignores them. Each extension gets its own small classloader that resolves class names only below that prefix.

That per-extension prefix is not decoration. It is what lets two extensions each ship a `com.example.Helper` without one silently running the other's bytecode. Each embedded extension also gets a `META-INF/btrace-extensions/<id>/extension.properties`, and the manifest carries a `BTrace-Embedded-Extensions` list that the agent reads at startup instead of scanning a directory. Same isolation as an installed extension, with the directory folded into the jar.

Two details I like. First, the published `io.btrace:btrace` artifact *is* a fat agent. It is built by this same plugin and already embeds the eight bundled extensions, which is why jbang users get `MetricsService` without installing anything. Your own `embedExtensions` entries are deduplicated by id against that list, so the plugin is really for adding what the engine does not carry: your own extension, or a third-party one.

Second, embedding does not launder permissions. The plugin reads `BTrace-Extension-Permissions` from the extension's API jar manifest, refuses to build if the attribute is missing rather than defaulting to "no permissions", and copies it into the embedded metadata. At runtime the embedded extension goes through the same privileged gate as a filesystem one, so the deploy line still has to say what is allowed:

```sh
java -javaagent:demo-btrace-agent.jar=allowExtensions=btrace-metrics MyApp
```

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

Probe names are exact binary names. A name that is not in the jar fails startup loudly rather than being ignored, which also keeps `probes=` from reaching outside the `META-INF/btrace-probes/` namespace. For a Spark job that means one jar in `spark.executor.extraJavaOptions`, with the extension and the startup probe inside it, and nothing else to distribute. The full walkthrough, including what the staged jar looks like when you `unzip -l` it, is [tutorial 08](https://github.com/btraceio/btrace/blob/v3.0.0-RC1/docs/tutorials/08-fat-agent.md).

## The ASM ceiling

This one is for the people who, like me, have had to explain to someone why their shiny new JDK broke the tracing tool.

BTrace's instrumentation engine is built on ASM. ASM only parses class files up to the major version it knows about and throws on anything newer. Every JDK release therefore meant: wait for ASM, bump ASM, re-validate the generated bytecode, release. Six months later, repeat.

BTrace 3.0 keeps ASM as the default backend, with a *validated* ceiling of class file version 71 (Java 27). That number is raised deliberately, after the instrumentation output has been checked on a new class file version, not automatically with every ASM dependency update. Anything above the ceiling is routed to a second backend built on the JDK's own [ClassFile API](https://openjdk.org/jeps/484) (`java.lang.classfile`, final since JDK 24). The JDK always understands the class file format it ships with, so this backend is forward-compatible by construction. Today that means JDK 28 early-access builds (class file version 72) get instrumented without BTrace knowing anything about them in advance.

The selection has three cases. Class file version 71 or below goes to ASM. Anything newer goes to the ClassFile API backend, which is compiled against Java 24 and loaded reflectively and lazily, the first time such a class arrives, so the rest of the agent stays Java 8 compatible and the jar is not even a multi-release jar. And if that load fails, the class stays uninstrumented and the attached client is told so, as `[BTRACE WARN] Could not instrument <class>` with the real cause. Handing the class to ASM instead would only have produced ASM's "unsupported class file version" and hidden the reason.

All probe kinds and handler parameters are supported on the new backend, with one documented gap: `@Duration` on `SYNC_ENTRY`/`SYNC_EXIT` handlers. The [backend document](https://github.com/btraceio/btrace/blob/v3.0.0-RC1/docs/architecture/InstrumentationBackends.md) has the rest.

## Wire protocol

Nobody will notice this one, which is the point. The client and the agent used to talk Java serialization. 3.0 defaults to a binary V2 protocol: [3-6x faster](https://github.com/btraceio/btrace/blob/v3.0.0-RC1/docs/architecture/Version2ProtocolArchitecture.md) command transmission and 2-5x smaller payloads, per the protocol benchmarks.

Every connection starts with a negotiation. The receiving side looks for the `BTR2` magic prefix and falls back to V1 if it is missing, so a 2.x client talks to a 3.0 agent and vice versa on dynamic attach, with no configuration. V1 itself is no longer the V1 you remember. Its payloads are encoded type by type instead of through `ObjectInputStream`, which closes the pre-authentication deserialization hole an unauthenticated peer on port 2020 used to have, and `-Dbtrace.comm.allowV1=false` turns the fallback off entirely where every peer is 3.0. The one wrinkle: a 3.0 client connecting to a 2.x agent waits for a V2 reply that never comes before falling back, which costs about 5 seconds on the first connect. If you know the agent is 2.x, `-Dbtrace.comm.protocol=v1` on the client skips the wait.

V2 sessions also notice when the other side goes quiet. The client sends a heartbeat once the deploy is confirmed, and an agent that misses enough of them closes the connection. The probe keeps running and becomes detached, exactly as if the client had closed its socket, so `btrace -lp` finds it and `btrace -r` resumes it. TCP keepalive backs this up for V1 sessions, where no heartbeat exists.
