"""農林水産省「農薬登録情報提供システム」から、ぶどうに使える登録農薬を集めて nouyaku.json を作る。

メーカー名だけが違う農薬は、有効成分・含有量・剤型・用途が同じことを確かめて1件にまとめる。

前回の nouyaku.json になかった農薬には、見つけた日を found に残す(画面のNEW表示に使う)。

使い方: python3 tools/build_nouyaku.py [--full] [--force]
ふだんは前回なかった登録だけ詳細ページ(成分や登録日)を読む。毎月1日と --full では全件を読み直す(数分)。
登録が急に減ったり増えたりしたときは、取得の失敗とみて書き換えずに止める。確かめたうえで進めるなら --force。
"""
import concurrent.futures, sys, time
import csv, datetime, html, http.cookiejar, io, json, pathlib, re, unicodedata, urllib.parse, urllib.request, zipfile

import rac

SITE = 'https://pesticide.maff.go.jp'
OUT = pathlib.Path(__file__).resolve().parent.parent / 'nouyaku.json'
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
opener.addheaders = [('User-Agent', 'nouyaku-list-builder/1.0')]


def get(path, data=None):
    body = urllib.parse.urlencode(data).encode() if data else None
    with opener.open(SITE + path, body, timeout=120) as r:
        return r.read()


def wide(s):
    """半角カナと半角の句読点だけを全角にする(数字や記号は登録どおり)。"""
    return re.sub('[\uff61-\uff9f]+', lambda m: unicodedata.normalize('NFKC', m[0]), s).strip()


MAKERS = """クミアイ ホクコー ホクサン サンケイ シンジェンタ ゼオン ホドガヤユーピーエル 日農 日産 日曹 日本化薬 協友 兼商 丸和 石原
三井東圧 住化 住友 新富士 一農 理研 宮内 海野 細井 上州石灰 田中 ＭＩＣ ＩＳＫ ＳＤＳ ＦＭＣ ＯＡＴ ＳＴ ＧＦ アグロス(?=ダイアジノン) [^印]+印(?=ボルドー液用)""".split()


def plain_name(name):
    """「日農アーデントフロアブル」→「アーデントフロアブル」"""
    return re.sub('「科研」$', '', re.sub('^(' + '|'.join(MAKERS) + ')[\\s　]*(?=.)', '', name))


def detail(no):
    """登録1件の詳細ページから、剤型・会社名・登録日・有効成分と含有量を読む。"""
    s = get(f'/agricultural-chemicals/details/{no}').decode()
    time.sleep(.2)
    text = lambda x: ' '.join(html.unescape(re.sub('<[^>]+>', ' ', x)).split())
    cell = lambda th: re.search(th + r'</th>\s*<td>(.*?)</td>', s, re.S)[1]
    if text(cell('登録番号')) != no:
        raise SystemExit(f'登録番号{no}の詳細ページを読めませんでした。')
    owner = [text(x) for x in re.findall(r'(?:<br/>|<td>)([^<]*?)（法人番号', '<td>' + cell('所在地'))] or [text(cell('所在地').split('<br/>')[-1])]
    parts = s[s.index('成分情報</div>'):s.index('end.成分情報')]
    active = sorted((wide(text(n)), unicodedata.normalize('NFKC', text(c))) for k, n, c in
                    re.findall(r'<th scope="col">([^<]*成分)</th>\s*<td>(.*?)</td>\s*<td>(.*?)</td>', parts, re.S) if k == '有効成分')
    if not active:
        raise SystemExit(f'登録番号{no}の有効成分を読めませんでした。')
    era, y, m, d = re.fullmatch(r'(昭和|平成|令和)(元|\d+)年(\d+)月(\d+)日', unicodedata.normalize('NFKC', text(cell('登録年月日')))).groups()
    year = {'昭和': 1925, '平成': 1988, '令和': 2018}[era] + (1 if y == '元' else int(y))
    return {'form': wide(text(cell('剤型'))), 'date': f'{year}-{int(m):02}-{int(d):02}', 'company': re.sub('株式会社|有限会社', '', '、'.join(owner)).strip(), 'active': active}


def merge(regs):
    """同じ農薬の登録を1件にする。登録によって違う使い方には、どの登録のものかを only(regsの番号)に残す。"""
    who = {}
    for i, x in enumerate(regs):
        for (how, purpose), pests in x['uses'].items():
            for p in pests or ['']:
                who.setdefault((how, purpose), {}).setdefault(p, []).append(i)
    uses = []
    for (how, purpose), pests in who.items():
        by = {}
        for p, ids in pests.items():
            by.setdefault(tuple(ids), []).append(p)
        for ids, ps in by.items():
            u = {'pests': [p for p in ps if p], 'purpose': purpose, 'how': how}
            if len(ids) < len(regs):
                u['only'] = ids
            uses.append(u)
    uses.sort(key=lambda u: 'only' in u)
    a = regs[0]
    return {'name': a['name'] if len(regs) == 1 else plain_name(a['name']), 'type': a['type'], 'kind': a['kind'],
            'form': a['form'], 'active': a['active'], **rac.lookup(a['type'], a['kind']), 'regs': [{'no': x['no'], 'name': x['name'], 'company': x['company'], 'date': x['date']} for x in regs], 'uses': uses}


def for_grape(crop):
    """この作物名の登録を、ぶどうに使えるか。"""
    if 'ぶどう' in crop:
        if re.match('(大粒種|小粒種)?ぶどう', crop):
            return True
        return 'を除く' not in crop  # 果樹類(…ぶどう…を除く)は使えない
    if re.match('(果樹類|落葉果樹|ベリー類等の小粒果実類)', crop):
        return '(' not in crop or 'を除く' in crop or crop in ('果樹類(施設栽培)', '果樹類(休眠期散布)')
    return bool(re.search('果樹', crop)) and 'その他果樹' not in crop


def same(x):
    return plain_name(x['name']), x['type'], x['kind']


def mark_found(out, old, today):
    """前回の一覧になかった農薬に、見つけた日を付ける。会社や登録番号だけが変わったものは新しい農薬としない。"""
    by_no = {r['no']: x for x in old for r in x['regs']}
    by_name = {same(x): x for x in old}
    for x in out:
        was = [by_no[r['no']] for r in x['regs'] if r['no'] in by_no] or [by_name[k] for k in [same(x)] if k in by_name]
        found = next((w['found'] for w in was if 'found' in w), None) if was else today
        if found:
            x['found'] = found


def main():
    today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date().isoformat()
    old = json.loads(OUT.read_text(encoding='utf-8'))['items'] if OUT.exists() else []
    page = get('/agricultural-chemicals/various-search/').decode()
    token = re.search(r'name="_csrf" value="([^"]+)"', page)[1]
    crops = json.loads(re.search(r'cropsListJson = (\[.*?\]);?\s*\n', page)[1])
    codes = [c['cropsNameCode'] for c in crops if for_grape(wide(c['cropsName']))]
    result = get('/agricultural-chemicals/various-search', {'_csrf': token, 'cropsCodes': ','.join(codes), 'cropsNameListLabel': 'ぶどう'}).decode()
    total = int(re.search(r'／([\d,]+)件', html.unescape(result))[1].replace(',', ''))
    z = zipfile.ZipFile(io.BytesIO(get('/agricultural-chemicals/csv', {'_csrf': token})))
    rows = next(r for r in (list(csv.DictReader(io.StringIO(z.read(n).decode('cp932')))) for n in z.namelist()) if '病害虫雑草' in r[0])
    if len({r['登録番号'] for r in rows}) != total:
        raise SystemExit(f'検索結果は{total}件ですが、CSVは{len({r["登録番号"] for r in rows})}件です。')

    items, skipped = {}, set()
    for r in rows:
        r = {k: wide(v or '') for k, v in r.items()}
        if not for_grape(r['作物名称']):
            skipped.add(r['作物名称'])
            continue
        x = items.setdefault(r['登録番号'], {'no': r['登録番号'], 'name': r['農薬の名称'], 'type': r['農薬の種類'], 'kind': r['用途'], 'uses': {}})
        totals = ' / '.join(v for v in (r[f'総使用回数{n}'] for n in '１２３４５') if v)
        how = [(k, v.replace('、 ', '、').replace('（', '(').replace('）', ')')) for k, v in [
            ('作物', r['作物名称']), ('使用目的', r['使用目的'] if r['病害虫雑草'] else ''), ('希釈倍数・使用量', r['希釈倍数使用量']),
            ('使用液量', r['散布液量']), ('使用時期', r['使用時期']), ('本剤の使用回数', r['本剤の使用回数']),
            ('有効成分を含む農薬の総使用回数', totals), ('使用方法', r['使用方法']), ('適用場所', r['適用場所']),
            ('適用地帯', r['適用地帯'].replace('未使用', '')), ('適用土壌', r['適用土壌']), ('混ぜる農薬', r['適用農薬名称']),
        ] if v and re.sub('[-－ー/ ]', '', v)]
        use = x['uses'].setdefault((tuple(how), '' if r['病害虫雑草'] else r['使用目的']), [])
        if r['病害虫雑草'] and r['病害虫雑草'] not in use:
            use.append(r['病害虫雑草'])
    before = {r['no'] for x in old for r in x['regs']}
    if old and '--force' not in sys.argv and (len(items) < len(before) * .9 or len(items.keys() - before) > 40):
        raise SystemExit(f'登録が前回の{len(before)}件から{len(items)}件(新規{len(items.keys() - before)}件)に変わりました。取得の失敗でないか確かめてください。')
    known = {} if '--full' in sys.argv or today.endswith('-01') else {
        r['no']: {'form': x['form'], 'date': r['date'], 'company': r['company'], 'active': [tuple(a) for a in x['active']]}
        for x in old if 'form' in x for r in x['regs']}
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for x, d in zip(items.values(), pool.map(lambda no: known.get(no) or detail(no), items)):
            x.update(d)
    groups = {}
    for x in sorted(items.values(), key=lambda x: (x['name'] != plain_name(x['name']), int(x['no']))):
        groups.setdefault((plain_name(x['name']), x['type'], x['kind'], x['form'], tuple(x['active'])), []).append(x)
    out = sorted(map(merge, groups.values()), key=lambda x: (x['type'], x['name'], int(x['regs'][0]['no'])))
    if old:
        mark_found(out, old, today)
    OUT.write_text(json.dumps({'date': today, 'sources': rac.SOURCES, 'items': out}, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    kinds = {}
    for x in out:
        kinds[x['kind']] = kinds.get(x['kind'], 0) + 1
    print(len(items), '登録 →', len(out), '件', kinds)
    print('新しく見つけた農薬:', [x['name'] for x in out if x.get('found') == today])
    print('除いた作物名:', sorted(skipped))
    print('使った作物名:', sorted({v for x in out for u in x['uses'] for k, v in u['how'] if k == '作物' and not re.match('(大粒種|小粒種)?ぶどう', v)}))


if __name__ == '__main__':
    main()
