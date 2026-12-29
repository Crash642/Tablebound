"""The probe of the D10.2 kit for the rounds that follow it (D10.2.1 …). Nothing of the kit is changed and nothing is left out.

    python tools/scene/witches_probe.py <folder of the round> --checks <checks of the kit> [--structure] [--browser <chrome>] [--json <new file>]

`probe_102.py` of the kit knows its own round by the letter: for another name it leaves out the demands of D10.2 (122 combinations,
the new variants) and always ends with 1. Here it runs as it is, from its own folder; only the name of the round is read to it as
«D10.2», so that all of its demands hold. On top of that a later round has to keep every size, anchor, length and beat of D10.2, and its
ritual has to stand at one size whatever is asked of it. Exit: 0 all passed, 1 differences, 2 cannot be judged, as in the kit.
"""
import argparse, base64, json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KEPT = HERE / 'witches_d10_2.json'

# the ritual alone, in an offline page: one size at rest, under control and in every blow; what `heroCells` may change and what not
RITUAL = r"""async ([d, src]) => {
 const url = src[d.entry], { draw } = await import(url), assets = {}, out = { fail: [], pot: null, cells: false };
 for (const a of d.assets) { const im = new Image(); im.src = src[a]; await im.decode(); assets[a] = im }
 const c = Object.assign(document.createElement('canvas'), { width: 1568, height: 1120 }), g = c.getContext('2d', { willReadFrequently: true });
 const at = (f) => { g.reset(); const said = draw(g, { variant: 'strike1', ageMs: 0, nowMs: 0, still: false, assets, ...f }); return { said, a: g.getImageData(0, 0, 1568, 1120).data } };
 const box = (a, k = 200) => { let l = 1568, t = 1120, r = -1, b = -1; for (let y = 0; y < 1120; y++) for (let x = 0; x < 1568; x++) if (a[(y * 1568 + x) * 4 + 3] >= k) { if (x < l) l = x; if (x > r) r = x; if (y < t) t = y; if (y > b) b = y } return [l, t, r + 1, b + 1] };
 const differs = (a, b, where = () => true) => { let n = 0; for (let i = 0; i < a.length; i += 4) if ((Math.abs(a[i + 3] - b[i + 3]) > 10 || (a[i + 3] > 16 && Math.max(Math.abs(a[i] - b[i]), Math.abs(a[i + 1] - b[i + 1]), Math.abs(a[i + 2] - b[i + 2])) > 24)) && where(i / 4 % 1568, i / 4 / 1568 | 0)) n++; return n };
 const pot = { visibleIds: ['pot'], grass: false, noLight: true, particles: false }, want = box(at({ ...pot, staticPose: true, control: false, spent: 0 }).a); out.pot = want;
 if (Math.abs(want[2] - want[0] - 397) > 12 || Math.abs(want[3] - want[1] - 401) > 12) out.fail.push('ritual pot is not 399x402: ' + want);
 const same = (n, f) => { const b = box(at({ ...pot, ...f }).a); if (b.some((v, i) => Math.abs(v - want[i]) > 1)) out.fail.push('ritual size ' + n + ': ' + b) };
 for (let spent = 0; spent < 8; spent++) { same('rest ' + spent, { staticPose: true, control: false, spent, nowMs: 777 * spent }); same('control ' + spent, { control: true, spent }) }
 for (let n = 1; n < 8; n++) for (const ageMs of [0, 270, 460, 498, 900, 1310]) same('strike' + n + ' ' + ageMs, { variant: 'strike' + n, ageMs });
 const all = { staticPose: true, control: false, spent: 3, grass: false }, eight = [[6, 3], [7, 3], [8, 3], [6, 4], [8, 4], [6, 5], [7, 5], [8, 5]];
 const bare = at(all), one = at({ ...all, heroCells: [[8, 3]] }); out.cells = differs(bare.a, one.a) > 500;
 if (out.cells) {
   if (differs(bare.a, at({ ...all, heroCells: [] }).a)) out.fail.push('empty heroCells draws something');
   if (differs(at({ ...all, heroCells: eight }).a, at({ ...all, heroCells: [...eight].reverse() }).a)) out.fail.push('heroCells depend on their order');
   // the boards themselves: their soft shadow may fall on the rock beside, their edge is up to 7 px thick
   const dry = { ...all, noShadow: true }, off = differs(at(dry).a, at({ ...dry, heroCells: [[8, 3]] }).a, (x, y) => x < 893 || x >= 1011 || y < 333 || y >= 455);
   if (off) out.fail.push('the support leaves its cell: ' + off + ' px');
   if (differs(at({ ...all, visibleIds: ['mom', 'yav'] }).a, at({ ...all, visibleIds: ['mom', 'yav'], heroCells: eight }).a)) out.fail.push('a support without the pot');
   if (differs(bare.a, at({ ...all, heroCells: [[7, 4], [9, 4], [2, 2]] }).a)) out.fail.push('a support where no hero can need it');
   const point = (p, q) => Array.isArray(p) && Array.isArray(q) && Math.hypot(p[0] - q[0], p[1] - q[1]) < .01;
   for (let n = 1; n < 8; n++) { const f = { variant: 'strike' + n, ageMs: 460, grass: false }, p = at(f), q = at({ ...f, heroCells: eight }), [X, Y] = p.said.arm.rim;
     if (!['edge', 'rim', 'G', 'foot'].every((k) => point(p.said.arm[k], q.said.arm[k]))) out.fail.push('strike' + n + ': the support moves the hand');
     const hid = differs(p.a, q.a, (x, y) => Math.hypot(x - X, y - Y) < 12); if (hid) out.fail.push('strike' + n + ': the support hides the touch, ' + hid + ' px') }
 }
 return out }"""


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('folder', type=Path)
    ap.add_argument('--checks', type=Path, required=True)
    ap.add_argument('--browser')
    ap.add_argument('--structure', action='store_true')
    ap.add_argument('--json')
    opt = ap.parse_args()
    root = opt.folder.resolve()
    sys.path.insert(0, str(opt.checks.resolve()))
    import probe_102 as probe

    read, name = probe.read_object, json.loads((root / 'manifest.json').read_text('utf-8-sig')).get('revision')
    probe.require(isinstance(name, str) and re.fullmatch(r'D10\.(2(\.\d+){0,2}|[3-9]|\d{2,})', name), f'Не ревизия после D10.2: {name!r}')

    def as_102(path):
        """The kit reads the manifest of the round: everything in it as it stands, the name as that of the kit's own round."""
        said = read(path)
        if Path(path).resolve() == root / 'manifest.json':
            said['revision'] = 'D10.2'
        return said
    probe.read_object = as_102
    code = probe.run(root, argparse.Namespace(structure=opt.structure, browser=opt.browser, json=opt.json))
    # and nothing D10.2 had is lost or moved
    base, probe.BASE = probe.BASE, KEPT
    m = probe.verify_slots(root)
    probe.BASE = base
    if opt.structure:
        return code
    d, src = m['slots']['hill.ritual'], {}
    for path in [d['entry'], *d['assets']]:
        kind = 'text/javascript' if path.endswith('.mjs') else 'image/' + Path(path).suffix[1:]
        src[path] = f'data:{kind};base64,' + base64.b64encode((root / path).read_bytes()).decode('ascii')
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(**({'executable_path': str(Path(opt.browser).resolve())} if opt.browser else {}))
        ritual = b.new_page(offline=True).evaluate(RITUAL, [d, src])
        b.close()
    if name == 'D10.2':                                    # its control pose is known to be small: the reason for the next round
        ritual['fail'] = [f for f in ritual['fail'] if not f.startswith('ritual size control')]
    print(json.dumps({'revision': name, 'ritual': ritual}, ensure_ascii=True))
    if opt.json:
        told = json.loads(Path(opt.json).read_text('utf8'))
        told.update(revision=name, read_as='D10.2', ritual=ritual, fail=told['fail'] + ritual['fail'])
        Path(opt.json).write_text(json.dumps(told, ensure_ascii=False, indent=2), 'utf8')
    return code or int(bool(ritual['fail']))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    try:
        sys.exit(main())
    except Exception as e:
        print(type(e).__name__, str(e)[:650], file=sys.stderr)
        sys.exit(2)
