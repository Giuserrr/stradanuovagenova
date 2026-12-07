#!/usr/bin/env python3
# build-en.py — genera la versione inglese (/en/...) di una pagina italiana.
#
# La pagina inglese NON si scrive a mano: e' la pagina italiana con i testi
# sostituiti da tools/i18n/en.json (coppie [italiano, inglese], una lista per pagina).
# Se cambia un testo italiano, il segmento risulta "mancante" e va ritradotto.
#
# Uso:
#   python tools/build-en.py missing /chi-siamo/   elenca i segmenti senza traduzione
#   python tools/build-en.py add /chi-siamo/       abbina tools/i18n/_in.txt (righe "[n] testo inglese",
#                                                  stessa numerazione di "missing"; "=" = uguale)
#                                                  ai segmenti mancanti, salva e costruisce
#   python tools/build-en.py build [/pagina/ ...]  ricostruisce (tutte quelle tradotte se senza argomenti)
#   python tools/build-en.py hreflang              mette i link hreflang nelle pagine italiane tradotte
#   python tools/build-en.py status                stato di tutte le pagine
#
# Dopo ogni build: node tools/sync-nav-footer.js --write (nav e footer inglesi).
# [Claude] 07/12/2026
import sys, os, re, json
from html.parser import HTMLParser

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
BASE = 'https://stradanuovagenova.com'
I18N = os.path.join(ROOT, 'tools', 'i18n')
MAP = json.load(open(os.path.join(I18N, 'map.json'), encoding='utf-8'))
PAGES, HAND, ANCH = MAP['pages'], set(MAP.get('handmade', [])), MAP.get('anchors', {})
DICT_PATH = os.path.join(I18N, 'en.json')
DICT = json.load(open(DICT_PATH, encoding='utf-8')) if os.path.exists(DICT_PATH) else {}
LOOK = {}
for _pg, _pairs in DICT.items():
    if _pg.startswith('_'): continue
    for a, b in _pairs: LOOK[a] = b

VOID = {'img', 'br', 'meta', 'link', 'source', 'input', 'hr', 'wbr', 'area', 'col', 'embed', 'track'}
ATTRS = ('alt', 'aria-label', 'placeholder', 'title')
META = ('description', 'og:title', 'og:description', 'twitter:title', 'twitter:description')
LDKEYS = {'name', 'description', 'headline', 'serviceType', 'audienceType', 'jobTitle', 'text', 'caption', 'alternateName', 'slogan'}


def fpath(p, en=False):
    q = PAGES[p] if en else p
    return os.path.join(ROOT, *q.strip('/').split('/'), 'index.html') if q != '/' else os.path.join(ROOT, 'index.html')


class Node:
    def __init__(s, tag, attrs, start, inner):
        s.tag, s.attrs, s.start, s.inner, s.end, s.kids, s.text = tag, dict(attrs), start, inner, None, [], False


class P(HTMLParser):
    def __init__(s, src):
        super().__init__(convert_charrefs=True)
        s.src = src; s.lines = [0]
        for m in re.finditer('\n', src): s.lines.append(m.end())
        s.root = Node('#root', [], 0, 0); s.root.end = len(src); s.stack = [s.root]

    def off(s):
        l, c = s.getpos(); return s.lines[l - 1] + c

    def handle_starttag(s, tag, attrs):
        o = s.off(); n = Node(tag, attrs, o, o + len(s.get_starttag_text()))
        s.stack[-1].kids.append(n)
        if tag in VOID: n.end = n.inner
        else: s.stack.append(n)

    def handle_startendtag(s, tag, attrs):
        o = s.off(); n = Node(tag, attrs, o, o + len(s.get_starttag_text())); n.end = n.inner
        s.stack[-1].kids.append(n)

    def handle_endtag(s, tag):
        o = s.off()
        for i in range(len(s.stack) - 1, 0, -1):
            if s.stack[i].tag == tag:
                for n in s.stack[i:]: n.end = o
                del s.stack[i:]; break

    def handle_data(s, data):
        if data.strip() and len(s.stack) > 1: s.stack[-1].text = True


def skip(n):
    c = n.attrs.get('class') or ''
    return (n.tag in ('script', 'style', 'iframe', 'svg') or (n.tag == 'nav' and 'site-nav' in c)
            or (n.tag == 'footer' and 'site-footer' in c) or 'skip-link' in c or 'google-reviews' in c
            or n.attrs.get('translate') == 'no')


def spans(src):
    """Elenco ordinato di (inizio, fine, tipo) dei pezzi traducibili."""
    p = P(src); p.feed(src); out = []; skips = []
    body = [n for n in p.root.kids if n.tag == 'html']
    def walk(n):
        if skip(n):
            skips.append((n.start, n.end)); return
        if n.text and n.tag not in ('html', 'body', 'head', 'main', 'article', 'section'):
            a, b = n.inner, n.end
            while a < b and src[a].isspace(): a += 1
            while b > a and src[b - 1].isspace(): b -= 1
            out.append((a, b, 'seg')); return
        for k in n.kids: walk(k)
    def find(n, tag):
        for k in n.kids:
            if k.tag == tag: return k
            r = find(k, tag)
            if r: return r
    b = find(p.root, 'body'); walk(b)
    h = find(p.root, 'head')
    t = find(h, 'title'); out.append((t.inner, t.end, 'seg'))
    for k in h.kids:
        if k.tag == 'meta' and (k.attrs.get('name') in META or k.attrs.get('property') in META):
            m = re.search(r'content="([^"]*)"', src[k.start:k.inner])
            if m and m.group(1).strip(): out.append((k.start + m.start(1), k.start + m.end(1), 'attr'))
    busy = [(a, c) for a, c, _ in out] + skips
    for m in re.finditer(r'<[a-zA-Z][^>]*>', src[b.start:b.end]):
        o = b.start + m.start()
        if any(a <= o < c for a, c in busy): continue
        for am in re.finditer(r'\s(%s)="([^"]*)"' % '|'.join(ATTRS), m.group(0)):
            if am.group(2).strip(): out.append((o + am.start(2), o + am.end(2), 'attr'))
    out.sort(); return out


def ld_blocks(src):
    return [(m.start(1), m.end(1)) for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', src, re.S)]


def ld_strings(obj, acc):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in LDKEYS and isinstance(v, str): acc.append(v)
            else: ld_strings(v, acc)
    elif isinstance(obj, list):
        for v in obj: ld_strings(v, acc)


def sources(src):
    seen, out = set(), []
    for a, b, _ in spans(src):
        s = src[a:b]
        if s not in seen: seen.add(s); out.append(s)
    for a, b in ld_blocks(src):
        acc = []; ld_strings(json.loads(src[a:b]), acc)
        for s in acc:
            if s not in seen: seen.add(s); out.append(s)
    return out


def built(p):
    return p in HAND or os.path.exists(fpath(p, True))


def relink(html, all_pages=False):
    def one(m):
        pre, path, frag = m.group(1), m.group(2), m.group(3) or ''
        if path in PAGES and (all_pages or built(path)):
            if frag and path in ANCH: frag = '#' + ANCH[path].get(frag[1:], frag[1:])
            return pre + PAGES[path] + frag
        return m.group(0)
    html = re.sub(r'(href=")(/[^"#?]*)(#[^"]*)?(?=")', one, html)
    return html


def ld_translate(obj, page):
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if k in LDKEYS and isinstance(v, str): obj[k] = tr(v)
            elif k == 'inLanguage': obj[k] = 'en'
            elif k in ('url', '@id', 'item', 'mainEntityOfPage') and isinstance(v, str) and v.startswith(BASE + page) and page != '/':
                obj[k] = BASE + PAGES[page] + v[len(BASE + page):]
            elif k in ('url', '@id', 'item') and isinstance(v, str) and v.startswith(BASE + '/'):
                rest = v[len(BASE):]; path, sep, frag = rest.partition('#')
                # le entita' globali (#org, #website, #store) restano quelle italiane
                if path in PAGES and path != '/' and built(path) and not (k == '@id' and frag in ('org', 'website', 'store')):
                    obj[k] = BASE + PAGES[path] + sep + frag
            else: ld_translate(v, page)
    elif isinstance(obj, list):
        for v in obj: ld_translate(v, page)


def tr(s):
    t = LOOK[s]
    return s if t == '=' else t


def alt_links(page):
    it, en = BASE + page, BASE + PAGES[page]
    return ('<link rel="alternate" hreflang="it" href="%s">\n<link rel="alternate" hreflang="en" href="%s">\n'
            '<link rel="alternate" hreflang="x-default" href="%s">\n' % (it, en, it))


def build(page):
    src = open(fpath(page), encoding='utf-8', newline='').read().replace('\r\n', '\n')
    miss = [s for s in sources(src) if s not in LOOK]
    if miss: raise SystemExit('%s: %d segmenti senza traduzione' % (page, len(miss)))
    out, last = [], 0
    lds = ld_blocks(src)
    edits = [(a, b, tr(src[a:b])) for a, b, _ in spans(src)]
    for a, b in lds:
        obj = json.loads(src[a:b]); ld_translate(obj, page)
        edits.append((a, b, '\n' + json.dumps(obj, ensure_ascii=False, indent=2) + '\n'))
    edits.sort()
    for a, b, new in edits:
        assert a >= last, 'sovrapposizione in ' + page
        out.append(src[last:a]); out.append(new); last = b
    out.append(src[last:]); h = ''.join(out)
    h = h.replace('<html lang="it">', '<html lang="en">', 1)
    h = re.sub(r'<link rel="alternate" hreflang="[^"]*" href="[^"]*">\n', '', h)
    en_url = BASE + PAGES[page]
    h, n = re.subn(r'<link rel="canonical" href="[^"]*">\n', '<link rel="canonical" href="%s">\n%s' % (en_url, alt_links(page)), h, count=1)
    assert n == 1, 'canonical mancante in ' + page
    h = re.sub(r'(<meta property="og:url" content=")[^"]*(")', r'\g<1>%s\2' % en_url, h, count=1)
    h = h.replace('content="it_IT"', 'content="en_GB"')
    h = relink(h)
    for a, b in DICT.get('_extra', {}).get(page, []):
        assert a in h, 'extra non trovato in %s: %s' % (page, a[:60]); h = h.replace(a, b)
    dst = fpath(page, True); os.makedirs(os.path.dirname(dst), exist_ok=True)
    open(dst, 'w', encoding='utf-8', newline='\n').write(h)
    words = len(re.sub(r'<[^>]+>', ' ', re.sub(r'<(script|style)[\s\S]*?</\1>', ' ', h)).split())
    print('costruita', PAGES[page], '(%d parole circa)' % words)


def save():
    json.dump(DICT, open(DICT_PATH, 'w', encoding='utf-8', newline='\n'), ensure_ascii=False, indent=1)


def main():
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else 'status'), sys.argv[2:]
    if cmd == 'missing':
        src = open(fpath(args[0]), encoding='utf-8', newline='').read().replace('\r\n', '\n')
        miss = [s for s in sources(src) if s not in LOOK]
        for i, s in enumerate(miss): print('[%d] %s' % (i, s))
        sp = os.path.join(I18N, '_missing.json')
        snaps = json.load(open(sp, encoding='utf-8')) if os.path.exists(sp) else {}
        if 'page' in snaps: snaps = {}
        snaps[args[0]] = miss
        json.dump(snaps, open(sp, 'w', encoding='utf-8'), ensure_ascii=False)
        print('--- %d mancanti' % len(miss))
    elif cmd == 'add':
        page = args[0]
        src = open(fpath(page), encoding='utf-8', newline='').read().replace('\r\n', '\n')
        miss = [s for s in sources(src) if s not in LOOK]
        raw = open(args[1] if len(args) > 1 else os.path.join(I18N, '_in.txt'), encoding='utf-8').read()
        parts = re.split(r'(?m)^\[(\d+)\] ?', raw)[1:]
        new = [parts[i + 1].strip() for i in range(0, len(parts), 2)]
        nums = [int(parts[i]) for i in range(0, len(parts), 2)]
        snaps = json.load(open(os.path.join(I18N, '_missing.json'), encoding='utf-8'))
        if page not in snaps: raise SystemExit('prima: missing %s' % page)
        snap = {'miss': snaps[page]}
        if nums != list(range(len(snap['miss']))): raise SystemExit('attese %d traduzioni numerate da 0, trovate %d' % (len(snap['miss']), len(nums)))
        # la numerazione e' quella dell'ultimo "missing"; cio' che nel frattempo e' gia' noto si salta
        for a, b in zip(snap['miss'], new):
            if a in LOOK: continue
            DICT.setdefault(page, []).append([a, b]); LOOK[a] = b
        save(); build(page)
    elif cmd == 'build':
        todo = args or [p for p in PAGES if p not in HAND and p in DICT]
        for p in todo: build(p)
    elif cmd == 'hreflang':
        for p in PAGES:
            if not built(p): continue
            f = fpath(p); h = open(f, encoding='utf-8', newline='').read()
            nl = '\r\n' if '\r\n' in h else '\n'
            h2 = re.sub(r'<link rel="alternate" hreflang="[^"]*" href="[^"]*">\r?\n', '', h)
            h2, n = re.subn(r'(<link rel="canonical" href="[^"]*">\r?\n)', lambda m: m.group(1) + alt_links(p).replace('\n', nl), h2, count=1)
            if n and h2 != h: open(f, 'w', encoding='utf-8', newline='').write(h2); print('hreflang', p)
    elif cmd == 'status':
        for p in PAGES:
            if p in HAND: print('a mano   ', p, '->', PAGES[p]); continue
            src = open(fpath(p), encoding='utf-8', newline='').read().replace('\r\n', '\n')
            ss = sources(src); miss = sum(1 for s in ss if s not in LOOK)
            print(('fatta    ' if not miss and built(p) else 'da fare  '), p, '->', PAGES[p], '(%d segmenti, %d mancanti)' % (len(ss), miss))


main()
