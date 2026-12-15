"""Generates the hand-laid-out diagrams for the BTrace 3 draft posts. Usage: diagrams.py <outdir>"""
import sys, os
sys.argv = [sys.argv[0], os.devnull, sys.argv[1]]
OUT = sys.argv[2]
INK, INK2, GRID, AXIS = '#191919', '#666666', '#e7e7e7', '#c2c2c2'
BLUE, ORANGE, AQUA = '#257de0', '#f47230', '#00b894'
FONT = 'system-ui, -apple-system, &quot;Segoe UI&quot;, Roboto, Helvetica, Arial, sans-serif'
MONO = 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace'
BOX = 'fill="#ffffff" stroke="#c2c2c2" stroke-width="1"'


def svg(w, h, title, desc, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'role="img" aria-labelledby="t d" font-family="{FONT}" font-size="13" fill="{INK}">\n'
            f'<title id="t">{title}</title>\n<desc id="d">{desc}</desc>\n'
            f'<rect width="{w}" height="{h}" fill="#ffffff"/>\n'
            '<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto"><path d="M0 0 L10 5 L0 10 z" fill="{INK2}"/></marker></defs>\n{body}\n</svg>\n')


def write(rel, content):
    p = os.path.join(OUT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        f.write(content)
    print('wrote', rel)


def t(x, y, s, anchor='start', fill=INK, size=13, weight=None, family=None):
    a = f' text-anchor="{anchor}"' if anchor != 'start' else ''
    wgt = f' font-weight="{weight}"' if weight else ''
    fam = f' font-family="{family}"' if family else ''
    return f'<text x="{x}" y="{y}"{a} fill="{fill}" font-size="{size}"{wgt}{fam}>{s}</text>'


def para(x, y, lines, fill=INK2, size=13, lh=17, anchor='start', family=None):
    return '\n'.join(t(x, y + i * lh, s, anchor, fill, size, family=family) for i, s in enumerate(lines))


def arrow(x1, y1, x2, y2, dash=False):
    d = ' stroke-dasharray="5 4"' if dash else ''
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{INK2}" stroke-width="1.5"{d} marker-end="url(#arr)"/>'


# ---------------------------------------------------------------- A. masked jar
W, H = 740, 318
parts = [(257, BLUE), (1970, ORANGE), (275, AQUA)]
total = sum(p for p, _ in parts)
x, bx = 16, []
for v, col in parts:
    w = (708 - 4) * v / total
    bx.append((x, w, v, col))
    x += w + 2
b = [t(16, 22, 'One jar, and what each class loader can see of it', weight=600, size=15),
     t(16, 40, f'The {total:,} class entries of the io.btrace:btrace jar that is published to Maven Central', fill=INK2)]
for x, w, v, col in bx:
    b.append(f'<rect x="{x:.1f}" y="58" width="{w:.1f}" height="28" rx="4" fill="{col}"/>')
    b.append(t(x + 8, 77, f'{v:,}', fill='#ffffff', weight=600))
cards = [
    (16, 'Visible: regular .class files', [
        'The probe API, the extension', 'APIs and the Loader. This is all', 'the bootstrap class loader, and',
        'therefore your application,', 'can ever see.'], 'bootstrap class loader'),
    (262, 'Masked: META-INF/btrace/', [
        'Agent, compiler, client and ASM,', 'stored as .classdata. To the JVM', 'these are not classes. BTrace',
        'defines them itself, on demand,', 'when it needs them.'], 'MaskedClassLoader'),
    (508, 'Masked, per extension', [
        'Eight bundled extensions, each', 'under its own directory in', 'META-INF/btrace-extensions/.', 'A loader resolves names only',
        'below its own prefix.'], 'one class loader per extension'),
]
for (cx, head, lines, loader), (sx, sw, v, col) in zip(cards, bx):
    mid = sx + sw / 2
    tx = min(max(mid, cx + 20), cx + 196)
    b.append(f'<path d="M{mid:.1f} 88 V100 H{tx:.1f} V112" fill="none" stroke="{AXIS}" stroke-width="1.5"/>')
    b.append(f'<rect x="{cx}" y="112" width="216" height="190" rx="6" {BOX}/>')
    b.append(f'<rect x="{cx + 14}" y="128" width="10" height="10" rx="2" fill="{col}"/>')
    b.append(t(cx + 30, 138, head, weight=600))
    b.append(para(cx + 14, 162, lines))
    b.append(f'<line x1="{cx + 14}" x2="{cx + 202}" y1="256" y2="256" stroke="{GRID}"/>')
    b.append(t(cx + 14, 274, 'loaded by', fill=INK2, size=12))
    b.append(t(cx + 14, 290, loader, weight=600))
write('btrace-3-under-the-hood/masked-jar.svg', svg(W, H,
      'Contents of the BTrace 3.0 jar by visibility',
      'A bar split into three parts: 257 regular class files visible to the bootstrap class loader; 1,970 masked classdata '
      'entries under META-INF/btrace loaded on demand by MaskedClassLoader; 275 masked classdata entries belonging to eight '
      'bundled extensions, each with its own class loader.', '\n'.join(b)))

# ---------------------------------------------------------------- B. backend selection
W, H = 740, 266
L, cell = 20, 29
X = lambda v: L + (v - 52) * cell
b = [t(16, 22, 'Which backend instruments a class', weight=600, size=15),
     t(16, 40, 'Decided per class, by its class file major version', fill=INK2)]
y = 96
b.append(f'<rect x="{X(52)}" y="{y}" width="{X(72) - X(52) - 2}" height="24" rx="4" fill="{BLUE}"/>')
b.append(f'<path d="M{X(72)} {y} h{3.2 * cell} l12 12 l-12 12 h-{3.2 * cell} z" fill="{ORANGE}"/>')
b.append(t(X(52) + 10, y + 16, 'ASM backend (the default)', fill='#ffffff', weight=600))
b.append(t(X(72) + 8, y + 16, 'ClassFile API', fill='#ffffff', weight=600))
b.append(f'<line x1="{X(72) - 1}" x2="{X(72) - 1}" y1="{y - 22}" y2="{y + 24}" stroke="{INK2}" stroke-width="1.5" stroke-dasharray="6 4"/>')
b.append(t(X(72) - 9, y - 12, 'validated ceiling: 71', 'end', INK2))
for major, lab in [(52, 'Java 8'), (55, '11'), (61, '17'), (65, '21'), (68, '24'), (71, '27'), (72, '28 EA')]:
    cx = X(major) + cell / 2
    b.append(f'<line x1="{cx}" x2="{cx}" y1="{y + 26}" y2="{y + 32}" stroke="{AXIS}"/>')
    b.append(t(cx, y + 46, str(major), 'middle', INK, 12, 600))
    b.append(t(cx, y + 62, lab, 'middle', INK2, 12))
b.append(t(16, y + 90, 'Class file version 71 or below', weight=600))
b.append(para(16, y + 108, ['Parsed and rewritten by ASM. The ceiling is raised by hand,',
                            'after the output has been checked on a new class file version.']))
b.append(t(410, y + 90, 'Anything newer', weight=600))
b.append(para(410, y + 108, ['Routed to the JDK&#8217;s own java.lang.classfile, loaded',
                             'lazily when the first such class arrives. If that load fails,',
                             'the class stays uninstrumented and the client is told why.']))
write('btrace-3-under-the-hood/backend-selection.svg', svg(W, H,
      'Instrumentation backend by class file version',
      'A number line of class file major versions from 52 (Java 8) upward. Versions up to 71 (Java 27) are handled by the ASM '
      'backend; version 72 (Java 28 early access) and anything newer goes to the ClassFile API backend.', '\n'.join(b)))

# ---------------------------------------------------------------- C. prepared-mode attach
W, H = 740, 500
CL, JV, TF = 120, 400, 640
b = [t(16, 22, 'Prepared mode: what happens at launch, and what happens at attach', weight=600, size=15),
     t(16, 40, 'java -javaagent:btrace.jar=port=0 MyApp, then btrace &lt;PID&gt; Probe.java', fill=INK2, family=MONO, size=12)]
for x, head, sub in [(CL, 'btrace client', 'same user, same host'), (JV, 'Target JVM', 'agent started with port=0'),
                     (TF, 'Token file', 'owner-only')]:
    b.append(f'<rect x="{x - 80}" y="58" width="160" height="42" rx="6" {BOX}/>')
    b.append(t(x, 76, head, 'middle', weight=600))
    b.append(t(x, 92, sub, 'middle', INK2, 12))
    b.append(f'<line x1="{x}" x2="{x}" y1="100" y2="{H - 14}" stroke="{AXIS}" stroke-width="1"/>')


def band(y, label):
    return (f'<rect x="16" y="{y}" width="708" height="20" rx="4" fill="#f3f3f3"/>' + t(26, y + 14, label, fill=INK2, size=12, weight=600))


def note(x, y, n, lines, w=250):
    h = 14 + 17 * len(lines)
    s = f'<rect x="{x - w / 2}" y="{y}" width="{w}" height="{h}" rx="4" fill="#ffffff" stroke="{AXIS}"/>'
    s += f'<circle cx="{x - w / 2 + 16}" cy="{y + 16}" r="9" fill="{INK}"/>' + t(x - w / 2 + 16, y + 20, str(n), 'middle', '#ffffff', 11, 600)
    return s + para(x - w / 2 + 32, y + 20, lines, fill=INK)


def msg(x1, x2, y, n, label, dash=False):
    lx = min(x1, x2) + 12
    s = arrow(x1, y, x2, y, dash)
    s += f'<circle cx="{lx + 9}" cy="{y - 13}" r="9" fill="{INK}"/>' + t(lx + 9, y - 9, str(n), 'middle', '#ffffff', 11, 600)
    lw = len(label) * 6.6 + 8
    s += f'<rect x="{lx + 22}" y="{y - 24}" width="{lw:.0f}" height="20" fill="#ffffff"/>'
    return s + t(lx + 26, y - 9, label)


b.append(band(112, 'At JVM launch'))
b.append(note(JV, 142, 1, ['Binds 127.0.0.1 only, on a port', 'the OS picks']))
b.append(msg(JV, TF, 222, 2, 'writes the token'))
b.append(note(JV, 236, 3, ['Publishes address, port and', 'token path as JVM properties']))
b.append(band(300, 'Later, when you attach'))
b.append(msg(CL, JV, 352, 4, 'Attach API: read the properties'))
b.append(msg(CL, TF, 412, 5, 'reads the token'))
b.append(t(CL + 38, 432, 'btrace doctor stops here', fill=INK2, size=12))
b.append(msg(CL, JV, 474, 6, 'connects on loopback, presents the token'))
write('btrace-3-production-attach/prepared-attach.svg', svg(W, H,
      'Prepared-mode attach sequence',
      'Sequence diagram. At launch the agent binds loopback on an OS-chosen port, writes an owner-only token file and publishes '
      'the address, port and token path as JVM properties. At attach time the client reads those properties through the Attach API, '
      'reads the token file, then connects on loopback and presents the token. btrace doctor performs the property read and checks that the token file is readable, and never connects.',
      '\n'.join(b)))

# ---------------------------------------------------------------- D. extension isolation
W, H = 740, 356
b = [t(16, 22, 'Where an extension lives inside the traced JVM', weight=600, size=15),
     t(16, 40, 'btrace-metrics as the example: a small API jar the probe links against, an implementation nobody else can see', fill=INK2)]
b.append(f'<rect x="16" y="56" width="708" height="{H - 72}" rx="8" fill="#f9f9f9" stroke="{GRID}"/>')
b.append(t(30, 78, 'Target JVM', fill=INK2, size=12, weight=600))
cols = [(30, 'Your probe', ['@Injected', 'MetricsService metrics;'], True, 'verified, restricted Java'),
        (272, 'Extension API jar', ['MetricsService', 'HistogramMetric'], True, 'bootstrap class path'),
        (514, 'Implementation', ['MetricsServiceImpl', 'HdrHistogram'], True, 'isolated class loader')]
for x, head, lines, mono, foot in cols:
    b.append(f'<rect x="{x}" y="92" width="196" height="112" rx="6" {BOX}/>')
    b.append(t(x + 14, 114, head, weight=600))
    b.append(para(x + 14, 138, lines, fill=INK, size=12, family=MONO))
    b.append(f'<line x1="{x + 14}" x2="{x + 182}" y1="172" y2="172" stroke="{GRID}"/>')
    b.append(t(x + 14, 190, foot, fill=INK2, size=12))
b.append(arrow(226, 148, 270, 148))
b.append(arrow(468, 148, 512, 148))
b.append(t(248, 138, 'links', 'middle', INK2, 12))
b.append(t(490, 138, 'indy', 'middle', INK2, 12))
# gate
b.append(f'<path d="M490 152 V222" stroke="{INK2}" stroke-width="1.5" stroke-dasharray="5 4" fill="none"/>')
b.append(f'<rect x="272" y="222" width="438" height="108" rx="6" fill="#ffffff" stroke="{INK2}" stroke-width="1.5"/>')
b.append(t(286, 244, 'The operator&#8217;s gate on that call site', weight=600))
b.append(t(286, 266, '-javaagent:btrace.jar=allowExtensions=btrace-metrics', family=MONO, size=12))
b.append(para(286, 288, ['Allowed: the invokedynamic call site binds to the real implementation.',
                         'Not allowed: it binds to a stub that throws, or to a no-op shim.']))
b.append(f'<rect x="30" y="222" width="196" height="108" rx="6" fill="#ffffff" stroke="{AXIS}" stroke-dasharray="5 4"/>')
b.append(t(44, 244, 'Application classes', weight=600))
b.append(para(44, 266, ['Never see the implementation,', 'and are never seen by it.', 'Nothing is added to the', 'application class path.']))
write('btrace-3-extensions/isolation.svg', svg(W, H,
      'How a BTrace extension is isolated inside the traced JVM',
      'Three boxes inside the target JVM: the probe, which links against the extension API jar on the bootstrap class path, which '
      'reaches the isolated implementation through an invokedynamic call site. The operator policy gates that call site: allowed '
      'binds the real implementation, not allowed binds a throwing stub or a no-op shim. Application classes are separate and '
      'neither see nor are seen by the implementation.', '\n'.join(b)))

# ---------------------------------------------------------------- E. size of the change
W, H = 740, 232
b = [t(16, 22, 'How much changed between 2.2.6 and 3.0.0', weight=600, size=15),
     t(16, 40, 'git log and git diff from the v2.2.6 tag to the v3.0.0 tag', fill=INK2)]
tiles = [('588', 'commits'), ('1,899', 'files touched'), ('+202K', 'lines added'), ('&#8722;31K', 'lines removed')]
for i, (v, lab) in enumerate(tiles):
    x = 16 + i * 180
    b.append(t(x, 92, v, size=30, weight=600))
    b.append(t(x, 112, lab, fill=INK2))
GRAY = '#c2c2c2'
segs = [(649, BLUE, 'Main source', '#ffffff'), (797, ORANGE, 'Tests', '#ffffff'), (241, AQUA, 'Docs and demos', '#ffffff'),
        (212, GRAY, 'Everything else', '#0b0b0b')]
x = 16
tot = sum(s[0] for s in segs)
b.append(t(16, 146, 'Files touched, by kind', fill=INK2))
lx = 16
for v, col, name, ink in segs:
    w = (708 - 6) * v / tot
    b.append(f'<rect x="{x:.1f}" y="156" width="{w:.1f}" height="28" rx="4" fill="{col}"/>')
    b.append(t(x + 8, 175, f'{v}', fill=ink, weight=600))
    b.append(f'<rect x="{lx}" y="200" width="10" height="10" rx="2" fill="{col}"/>')
    b.append(t(lx + 16, 210, name, fill=INK2))
    lx += 150
    x += w + 2
write('btrace-3-for-2x-users/change-size.svg', svg(W, H,
      'Size of the change between BTrace 2.2.6 and 3.0.0',
      '588 commits touching 1,899 files, 202,485 lines added and 30,660 removed. Of the files, 649 are under src/main, '
      '797 under src/test, 241 are documentation and demos, and 212 are everything else.', '\n'.join(b)))
