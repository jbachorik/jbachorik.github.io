---
layout: post
title: "BTrace 3.0 Extensions: Isolation, Permissions, and an OTel Exporter in 600 Lines"
description: "How BTrace 3.0 extensions run third-party code inside a traced JVM without touching its classpath, why the operator grants permissions, and what a small OpenTelemetry exporter looks like."
image: /assets/images/btrace-3-extensions/03-metrics-and-permissions-poster.jpg
date: 2026-12-23
categories: [java, btrace, jvm]
tags: [btrace, extensions, opentelemetry, jvm]
series: btrace-3
---

A BTrace probe is not allowed to do much. No loops, no new threads, no calls into arbitrary code. That is what makes it safe to load into a running JVM, and it is also why, sooner or later, you want something the verifier will never let you write: a real histogram, a network socket, a metrics client.

BTrace 2.x had one usual answer to that, and I could never describe it with a straight face. BTrace 3.0 has extensions. This post is about what an extension is, who gets to decide whether it runs, and how little code one takes.

## A histogram, from a probe

The 2.x `Aggregations` API is gone, and the thing that replaced it is a good place to meet extensions. Here is a probe tracking latency percentiles with `btrace-metrics`, HdrHistogram under the hood:

```java
import io.btrace.metrics.MetricsService;
import io.btrace.metrics.histogram.HistogramMetric;
import io.btrace.metrics.histogram.HistogramSnapshot;

@BTrace
public class LatencyHistogram {
  @Injected(optional = true)
  private static MetricsService metrics;

  private static HistogramMetric chargeCardLatency;

  @OnMethod(clazz = "OrderService", method = "chargeCard", location = @Location(Kind.RETURN))
  public static void onChargeCardReturn(@Duration long durationNanos) {
    if (chargeCardLatency == null) {
      chargeCardLatency = metrics.histogramMillis("chargeCard.latency");
    }
    chargeCardLatency.record(durationNanos / 1_000_000);
  }

  @OnTimer(5000)
  public static void report() {
    if (chargeCardLatency != null) {
      HistogramSnapshot h = chargeCardLatency.snapshot();
      println("chargeCard p50=" + h.p50() + "ms p95=" + h.p95() + "ms p99=" + h.p99() + "ms");
    }
  }
}
```

`@Injected` is the whole API surface from the script's point of view: ask for a service, get a service. Deploy it and every five seconds you get a line of percentiles for the method you care about, computed by a real histogram library rather than by whatever you could squeeze through the verifier.

## The uncomfortable part

Look at what that extension needs in order to work: HdrHistogram, a third-party library, loaded and running *inside the JVM you are observing*, plus the reflection and threading that come with it.

In 2.x the usual way to get code like that into a probe was the `libs=` profiles, which appended jars to the global classpath of the application and hoped nothing conflicted. Unless the jar was written as a BTrace service, calling into it also required unsafe mode, euphemistically called "trusted", so the verifier was off too. A "safe" tracing tool mutating the application classpath and switching off its own safety net so that it can compute a percentile. The profiles are gone, and I do not miss them.

## Isolation

The replacement is the extension framework. An extension is a pair of jars. A small API jar (the `MetricsService` interface and its metric types) lands on the bootstrap classpath so probes can link against it. The implementation, HdrHistogram included, is loaded in isolation and bridged to the probe through an `invokedynamic` call site. The application never sees the implementation, and the implementation cannot link against the application's classes; it gets at them only reflectively, through objects the probe hands it.

![Inside the target JVM: the probe links against the extension API jar on the bootstrap class path, which reaches the isolated implementation through an invokedynamic call site gated by the operator's policy]({{ site.baseurl }}/assets/images/btrace-3-extensions/isolation.svg)

## Permissions, granted by the operator

Every extension declares what it needs, and the BTrace Gradle plugin computes most of that by statically scanning the implementation for JDK APIs that imply a permission. With the plugin's default settings, an extension cannot quietly forget to mention that it uses reflection or starts threads. `btrace-metrics` ends up declaring `THREADS`, `REFLECTION` and `CLASSLOADER`, all three privileged. A privileged extension does not link unless the *operator* of the target JVM allows it, as an agent argument or in a policy file:

```sh
java -javaagent:btrace.jar=allowExtensions=btrace-metrics MyApp
```

There is deliberately no client-side flag. The person deploying a probe does not get to grant themselves reflection or threads on a JVM they do not own. When an extension is blocked, the agent says so, and says why:

```
$ btrace -le <PID>
Failed Extensions:
  1. btrace-metrics: Blocked privileged extension. Required=[THREADS, REFLECTION, CLASSLOADER]
```

This is where the `optional = true` in the probe above earns its keep. When the operator has not allowed the extension, the probe still deploys, and the field is bound to a stub that throws on every call. The failure is visible and local, not fatal. If you would rather have the calls do nothing, ask for a no-op shim instead: per field with `@Injected(optional = true, mode = SHIM)`, or for every injection in the target JVM that does not set its own mode with `-Dbtrace.extension.shimMode=shim`. Without `optional = true` and without shim mode there is no fallback, and the deployment fails fast.

Here is exactly that as a replay of a real run: the blocked extension, `-le` explaining why, the policy file, and then the same probe printing real percentiles. Nothing changes between the two deployments except the agent's policy.

<video controls muted playsinline preload="metadata" poster="{{ site.baseurl }}/assets/images/btrace-3-extensions/03-metrics-and-permissions-poster.jpg" style="max-width: 100%;">
  <source src="{{ site.baseurl }}/assets/images/btrace-3-extensions/03-metrics-and-permissions.mp4" type="video/mp4">
</video>

The scenario is [demo 03](https://github.com/btraceio/btrace/tree/v{{ site.btrace_version }}/demos/03-metrics-and-permissions), and the guided version is [tutorial 04](https://github.com/btraceio/btrace/blob/v{{ site.btrace_version }}/docs/tutorials/04-extensions-and-permissions.md).

## What ships in the box

Metrics is one of eight extensions that ship with 3.0. The others:

- StatsD export, which predates 3.0 and remains the proven way to push numbers at a real backend.
- An OpenTelemetry exporter, which gets its own section below.
- Runtime contracts: latency budgets, call-rate limits and assertions checked on live calls.
- A small utilities extension, a printer service.
- Three aimed at AI workloads: LLM call tracing (tokens, latency, estimated cost per model), RAG quality (vector store query latency and similarity scores), and a GPU bridge for ONNX Runtime, DJL and TensorFlow inference timing.

A `btracex` CLI, with a small TUI, lists and inspects what is installed and edits the policy. Third-party extensions have an [extension registry](https://github.com/btraceio/btrace-extensions).

### The AI ones

The AI extensions exist because "which method is slow" has, for a lot of applications, turned into "which model call is slow and how many tokens did it burn". The answer is produced the same way as any other BTrace answer: a probe on the client method, nothing added to the application, nothing left behind when the probe goes.

[Demo 04](https://github.com/btraceio/btrace/tree/v{{ site.btrace_version }}/demos/04-llm-trace) puts `btrace-llm-trace` and a latency contract on a mocked chat-completion client, and reads back tokens, estimated cost and the calls that blew the budget.

<video controls muted playsinline preload="metadata" poster="{{ site.baseurl }}/assets/images/btrace-3-extensions/04-llm-trace-poster.jpg" style="max-width: 100%;">
  <source src="{{ site.baseurl }}/assets/images/btrace-3-extensions/04-llm-trace.mp4" type="video/mp4">
</video>

[Demo 05](https://github.com/btraceio/btrace/tree/v{{ site.btrace_version }}/demos/05-rag-and-inference) does the same for retrieval and inference: similarity scores, empty retrievals and embedding latency, from `btrace-rag-quality` and `btrace-gpu-bridge`.

<video controls muted playsinline preload="metadata" poster="{{ site.baseurl }}/assets/images/btrace-3-extensions/05-rag-and-inference-poster.jpg" style="max-width: 100%;">
  <source src="{{ site.baseurl }}/assets/images/btrace-3-extensions/05-rag-and-inference.mp4" type="video/mp4">
</video>

## How small is an extension? The OTel exporter

To get a feel for how little an extension is, here is the one that started as a weekend experiment and ended up in the bundled set: `btrace-otel`. I wanted to know whether BTrace could speak OpenTelemetry. The API is one interface, `OTel`, with a handful of methods. The implementation is roughly six hundred lines. It keeps spans in a lock-free bounded queue, aggregates counters and gauges per name, and posts both to `<endpoint>/v1/traces` and `<endpoint>/v1/metrics` from a background thread once per flush interval.

```java
import io.btrace.otel.OTel;

@BTrace
public class CheckoutSpans {
  @Injected
  private static OTel otel;

  @OnMethod(clazz = "com.example.OrderService", method = "checkout", location = @Location(Kind.RETURN))
  public static void onCheckout(@Duration long durationNanos) {
    otel.span("OrderService.checkout", durationNanos);
    otel.counter("orders.checkout", 1);
  }
}
```

Notice there is no start and no end call. BTrace already knows when the method returned and how long it took, so the span is built after the fact: the end timestamp is taken when `span()` is called, the start is end minus duration.

On its own, each such span is the root of a fresh trace. To hang it off the application's trace, `spanInTrace(traceId, parentSpanId, ...)` takes the ids, which a script can carry in `@TLS` fields after picking them off a `traceparent` header at the request boundary. `newTraceId()`, `newSpanId()` and `spanWithIds(...)` let one script build a small tree of its own. Counters go out as monotonic sums with delta temporality, the kind that adds up correctly on the receiving side. Gauges export the last value set since the previous export.

The extension runs inside the traced JVM. It takes its settings from the probe's script arguments first, then from `btrace.otel.*` system properties on the application's command line. Because it opens sockets, starts a thread and reads those properties, it declares `NETWORK`, `THREADS` and `SYSTEM_PROPS`, and goes through the same operator gate as everything above:

```sh
java -javaagent:btrace.jar=allowExtensions=btrace-otel \
     -Dbtrace.otel.endpoint=http://otel-collector:4318 \
     -Dbtrace.otel.service.name=order-service \
     MyApp
```

### What it does not do

What it does not do matters as much as what it does:

- No retry with backoff, and no `Retry-After` handling on the transport.
- No compression or authentication headers, and no `OTEL_*` environment variables.
- No histograms or attribute sets on metrics.
- It does not read the application's active OpenTelemetry context. If you want correlation, your script carries the ids.

In the test suite, the payloads are decoded against the official OTLP protobuf schema by a strict parser that rejects unknown fields and wrong types, but it has not yet been run against a real collector and a real backend. The honest summary is "BTrace can export spans and counters to an OTLP endpoint", with a short, public list of what a production integration would still need.

What the exercise did show is that the framework makes the boring part free. Isolation and permissions came with the first commit. A weekend extension gets exactly the same gate as the bundled ones, and once it earned its keep, the same tests.

If you want to write one, [tutorial 06](https://github.com/btraceio/btrace/blob/v{{ site.btrace_version }}/docs/tutorials/06-write-your-own-extension.md) builds one from scratch in about half an hour.
