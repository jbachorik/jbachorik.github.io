"""Generates the SVG figures for the BTrace 3 draft posts. Usage: charts.py <session.jsonl> <outdir>"""
import json, re, sys, os, collections

SESSION, OUT = sys.argv[1], sys.argv[2]
INK, INK2, GRID, AXIS = '#191919', '#666666', '#e7e7e7', '#c2c2c2'
BLUE, ORANGE, AQUA = '#257de0', '#f47230', '#00b894'
FONT = 'system-ui, -apple-system, &quot;Segoe UI&quot;, Roboto, Helvetica, Arial, sans-serif'
MONO = 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace'


def svg(w, h, title, desc, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'role="img" aria-labelledby="t d" font-family="{FONT}" font-size="13" fill="{INK}">\n'
            f'<title id="t">{title}</title>\n<desc id="d">{desc}</desc>\n'
            f'<rect width="{w}" height="{h}" fill="#ffffff"/>\n{body}\n</svg>\n')


def write(rel, content):
    p = os.path.join(OUT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        f.write(content)
    print('wrote', rel)


def t(x, y, s, anchor='start', fill=INK, size=13, weight=None, family=None, extra=''):
    a = f' text-anchor="{anchor}"' if anchor != 'start' else ''
    wgt = f' font-weight="{weight}"' if weight else ''
    fam = f' font-family="{family}"' if family else ''
    return f'<text x="{x}" y="{y}"{a} fill="{fill}" font-size="{size}"{wgt}{fam}{extra}>{s}</text>'


ARROW = ('<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
         f'orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="{INK2}"/></marker></defs>')

# ---------------------------------------------------------------- 1. throughput (measured)
samples = [524.4, 533.8, 524.5, 529.4, 538.5, 534.8, 527.0, 523.3, 529.2, 431.2, 203.1, 202.0, 200.4, 199.8, 202.9, 202.6, 202.6, 201.9, 198.4, 195.3, 389.8, 532.0, 533.7, 523.8, 528.1, 542.0, 537.3, 528.1, 526.6, 524.3, 530.3]
ATT, DET = 9, 20  # probe attached after sample 9, client exited after sample 20 (1-based counts)
W, H = 740, 360
L, R, T, B = 56, 24, 56, 44
pw, ph = W - L - R, H - T - B
n = len(samples)
X = lambda i: L + pw * (i * 2) / (n * 2)          # sample i ends at t = 2*(i+1) s
xs = lambda sec: L + pw * sec / (n * 2)
Y = lambda v: T + ph * (1 - v / 600)
b = [t(L, 22, 'Throughput of the hot loop, as printed by the application', weight=600, size=15),
     t(L, 40, 'Million calls per second, one sample every 2 s', fill=INK2)]
x0, x1 = xs(ATT * 2), xs(DET * 2)
b.append(f'<rect x="{x0:.1f}" y="{T}" width="{x1 - x0:.1f}" height="{ph}" fill="#f3f3f3"/>')
b.append(t((x0 + x1) / 2, T + 18, 'probe attached', 'middle', INK2))
for v in (0, 200, 400, 600):
    b.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{AXIS if v == 0 else GRID}" stroke-width="1"/>')
    b.append(t(L - 8, Y(v) + 4, str(v), 'end', INK2, 12))
for sec in range(0, n * 2 + 1, 10):
    b.append(t(xs(sec), H - B + 18, f'{sec} s', 'middle', INK2, 12))
pts = [(xs((i + 1) * 2), Y(v)) for i, v in enumerate(samples)]
b.append(f'<polyline fill="none" stroke="{BLUE}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" points="'
         + ' '.join(f'{x:.1f},{y:.1f}' for x, y in pts) + '"/>')
for i in (0, 14, n - 1):
    b.append(f'<circle cx="{pts[i][0]:.1f}" cy="{pts[i][1]:.1f}" r="4" fill="{BLUE}" stroke="#fff" stroke-width="2"/>')
base = sum(samples[:ATT]) / ATT
att = sum(samples[10:DET]) / (DET - 10)
after = sum(samples[21:]) / len(samples[21:])
b.append(t(pts[0][0] + 4, pts[0][1] - 12, f'{base:.0f} M/s before', weight=600))
b.append(t(pts[14][0], pts[14][1] + 24, f'{att:.0f} M/s with an empty handler', 'middle', weight=600))
b.append(t(pts[-1][0], pts[-1][1] - 12, f'{after:.0f} M/s after', 'end', weight=600))
b.append(t(xs(46), Y(330), 'client exits,', fill=INK2))
b.append(t(xs(46), Y(330) + 16, 'bytecode restored', fill=INK2))
write('btrace-3-production-attach/throughput.svg', svg(W, H,
      'Hot loop throughput before, during and after a BTrace probe',
      f'Line chart. About {base:.0f} million calls per second before the probe, about {att:.0f} million while an empty '
      f'probe handler is attached to the hot method, and about {after:.0f} million again within four seconds of the client exiting.',
      '\n'.join(b)))
print('throughput means', base, att, after)

# ---------------------------------------------------------------- session data
outs = collections.defaultdict(str)
tool = {}
for line in open(SESSION, encoding='utf-8'):
    d = json.loads(line)
    c = d.get('message', {}).get('content') if isinstance(d.get('message'), dict) else None
    if not isinstance(c, list):
        continue
    for blk in c:
        if blk.get('type') == 'tool_use':
            tool[blk['id']] = blk
        elif blk.get('type') == 'tool_result':
            x = blk.get('content')
            x = x if isinstance(x, str) else ' '.join(p.get('text', '') for p in x)
            outs['all'] += '\n' + x
alltext = outs['all']

# ---------------------------------------------------------------- 2. stalls swimlane
slow = [(int(ms), int(ts), th) for ms, ts, th in re.findall(r'slow authorize ms=(\d+) t=(\d+) thread=(checkout-\d)', alltext)]
refresh = [(int(ts), th) for ts, th in re.findall(r'refresh START t=(\d+) thread=(checkout-\d)', alltext)]
print('slow', len(slow), 'refresh', len(refresh))
t0 = min(ts for ts, _ in refresh) - 100
tmax = max(ts for _, ts, _ in slow) + 100
W, H = 740, 300
L, R, T, B = 92, 20, 78, 40
pw = W - L - R
lanes = ['checkout-0', 'checkout-1', 'checkout-2', 'checkout-3']
lane_h = 40
X = lambda ts: L + pw * (ts - t0) / (tmax - t0)
b = [t(L - 76, 22, 'Slow authorize calls land on all four workers at once', weight=600, size=15),
     t(L - 76, 40, 'PaymentClient.authorize calls over 100 ms, by worker thread, with the start of each refreshSession', fill=INK2)]
# legend
ly = 60
b.append(f'<rect x="{L - 76}" y="{ly - 9}" width="22" height="10" rx="2" fill="{BLUE}"/>')
b.append(t(L - 48, ly, 'authorize call, start to return', fill=INK2))
lx = L + 170
b.append(f'<path d="M{lx} {ly - 11} v14" stroke="{ORANGE}" stroke-width="3" stroke-linecap="round"/>')
b.append(f'<circle cx="{lx}" cy="{ly - 11}" r="4" fill="{ORANGE}"/>')
b.append(t(lx + 10, ly, 'refreshSession starts on this thread', fill=INK2))
for i, name in enumerate(lanes):
    y = T + i * lane_h
    b.append(f'<line x1="{L}" x2="{W - R}" y1="{y + lane_h}" y2="{y + lane_h}" stroke="{GRID}"/>')
    b.append(t(L - 10, y + lane_h / 2 + 4, name, 'end', INK2, 12, family=MONO))
b.append(f'<line x1="{L}" x2="{W - R}" y1="{T}" y2="{T}" stroke="{GRID}"/>')
sec = 0
while t0 + 100 + sec * 500 <= tmax:
    ts = t0 + 100 + sec * 500
    b.append(f'<line x1="{X(ts):.1f}" x2="{X(ts):.1f}" y1="{T + 4 * lane_h}" y2="{T + 4 * lane_h + 5}" stroke="{AXIS}"/>')
    b.append(t(X(ts), T + 4 * lane_h + 20, f'{sec * 0.5:g} s', 'middle', INK2, 12))
    sec += 1
for ms, ts, th in slow:
    i = lanes.index(th)
    y = T + i * lane_h + (lane_h - 14) / 2
    xa, xb = X(ts - ms), X(ts)
    b.append(f'<rect x="{xa:.1f}" y="{y:.1f}" width="{xb - xa:.1f}" height="14" rx="3" fill="{BLUE}"/>')
for ts, th in refresh:
    i = lanes.index(th)
    y = T + i * lane_h
    b.append(f'<path d="M{X(ts):.1f} {y + 6} v{lane_h - 12}" stroke="#fff" stroke-width="7" stroke-linecap="round"/>')
    b.append(f'<path d="M{X(ts):.1f} {y + 6} v{lane_h - 12}" stroke="{ORANGE}" stroke-width="3" stroke-linecap="round"/>')
    b.append(f'<circle cx="{X(ts):.1f}" cy="{y + 6}" r="4" fill="{ORANGE}" stroke="#fff" stroke-width="1.5"/>')
write('btrace-3-agentic-investigation/stalls.svg', svg(W, H,
      'Slow authorize calls by worker thread',
      f'Timeline with one lane per checkout worker. {len(refresh)} refreshSession calls start about 0.6 to 0.8 seconds apart, each on one worker; '
      'after each one, the authorize calls of all four workers take 190 to 460 ms and return within about 25 ms of each other.',
      '\n'.join(b)))

# ---------------------------------------------------------------- 3. deepScore ok vs throw
ok = [int(x) for x in re.findall(r'deepScore ok ms=(\d+)', alltext)]
thr = [int(x) for x in re.findall(r'deepScore THROW ms=(\d+)', alltext)]
print('deepScore ok', len(ok), min(ok), max(ok), 'throw', len(thr), min(thr), max(thr))
W, H = 740, 280
L, R = 190, 24
pw = W - L - R
X = lambda v: L + pw * v / 40
b = [t(16, 22, 'The &#8220;timed out&#8221; calls are no slower than the ones that return', weight=600, size=15),
     t(16, 40, 'FraudScreen.deepScore, duration of every call seen by the probe; one dot per call', fill=INK2)]
rows = [('returned a score', ok, BLUE, 142), ('threw RiskServiceException', thr, ORANGE, 232)]
for label, vals, col, base_y in rows:
    cnt = collections.Counter(vals)
    b.append(f'<line x1="{L}" x2="{W - R}" y1="{base_y}" y2="{base_y}" stroke="{AXIS}"/>')
    words = label.split(' ', 1)
    b.append(t(16, base_y - 36, words[0], 'start', INK, 13, 600))
    b.append(t(16, base_y - 20, words[1], 'start', INK, 13, 600))
    b.append(t(16, base_y - 3, f'{len(vals)} calls, {min(vals)}&#8211;{max(vals)} ms', 'start', INK2, 12))
    for v, c in sorted(cnt.items()):
        for k in range(c):
            b.append(f'<circle cx="{X(v):.1f}" cy="{base_y - 8 - k * 11}" r="4.5" fill="{col}" stroke="#fff" stroke-width="1"/>')
for v in range(0, 41, 10):
    b.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="232" y2="237" stroke="{AXIS}"/>')
    b.append(t(X(v), 253, f'{v} ms', 'middle', INK2, 12))
write('btrace-3-agentic-investigation/deepscore.svg', svg(W, H,
      'deepScore durations: returned versus threw',
      f'Two dot plots on one millisecond axis. {len(ok)} calls that returned took {min(ok)} to {max(ok)} ms; '
      f'{len(thr)} calls that threw RiskServiceException took {min(thr)} to {max(thr)} ms. The two ranges overlap completely.',
      '\n'.join(b)))
