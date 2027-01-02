# -*- coding: utf-8 -*-
# 월배당 트래커 — 커밋 전 사이클 완성도 점검
# 사용: cd github/montly-div && python3 scripts/검증_사이클완성도.py
# index.html의 curKey/헤더를 '이번 사이클'로 보고, 각 데이터 파일이 이번 사이클로 갱신됐는지 ✅/❌ 출력.
# 특히 '과표(이번 사이클)'가 미갱신이면 ❌로 크게 표시 — 2026/07 월중에 과표 누락 재발 방지용.
import json, re, os, sys
sys.stdout.reconfigure(encoding="utf-8")  # Windows 콘솔(cp949)에서 ✅/❌ 출력 오류 방지
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # repo root
def rp(*a): return os.path.join(ROOT, *a)

h = open(rp("index.html"), encoding="utf-8").read()

# ── 이번 사이클 마커 (index.html = 기준) ──
# 2026-08-28: curKey 리터럴 → CYCLE_KEY/CYCLE_TYPE 전역 상수로 전환됨 (구버전도 폴백 지원)
curKey = (re.search(r'const CYCLE_KEY\s*=\s*"([^"]+)"', h)
          or re.search(r'const curKey\s*=\s*"([^"]+)"', h) or [None, "?"])[1]
cycleType = (re.search(r'const CYCLE_TYPE\s*=\s*"([^"]+)"', h) or [None, None])[1]
hdr = (re.search(r'//\s*PRICE_UPDATES[^\n]*', h) or [""])[0]
cyc = cycleType or ("월중" if "월중" in hdr else ("월말" if "월말" in hdr else "?"))
if cycleType and cycleType not in hdr:
    print("  ⚠ CYCLE_TYPE(%s)과 PRICE_UPDATES 헤더 사이클이 다릅니다 — 확인 필요" % cycleType)
hdrdate = re.search(r'(\d{4})/(\d{1,2})/(\d{1,2})\s*갱신', hdr)
macros = re.findall(r'"(\d{4}-\d{2}-\d{2})":\s*\[', h)
macro_latest = max(macros) if macros else None
# curKey "26-7" → "2026/07"
yy, nn = curKey.split("-")
cyc_prefix = f"20{yy}/{int(nn):02d}"

# ── RAW에서 월중/월말 코드 그룹 ──
s = h.index("const RAW"); e = h.index("\n];", s); raw = h[s:e]
rows = re.findall(r'\[((?:"[^"]*"|null|\{\}|[^\[\]])*?)\]', raw)
groups = {"월중": [], "월말": []}
for row in rows:
    p = re.findall(r'"([^"]*)"', row)
    if len(p) >= 8 and p[7] in groups:
        groups[p[7]].append(p[4])

def load(f): return json.load(open(rp("data", f), encoding="utf-8"))
tb = load("tax-base.json"); tbx = load("tax-base-extra.json")
alltb = {**tb["data"], **tbx["data"]}
exp = load("expense.json"); hold = load("holdings.json")

def top_date(code):
    r = alltb.get(code)
    return r[0][0] if r and r[0] else None

def group_latest(codes):
    c = Counter(top_date(x) for x in codes if top_date(x))
    return c.most_common(1)[0] if c else (None, 0)

mz = group_latest(groups["월중"]); me = group_latest(groups["월말"])
active_latest = mz[0] if cyc == "월중" else me[0]
tax_ok = bool(active_latest and active_latest.startswith(cyc_prefix))

# 배당 주기 대조 (2027-01-01 추가): 과표 배당락일(15일 전후=월중, 월말=월말)이 트래커가 그 달에 쓰는 주기와 같은지.
# 전환 종목이 DT_SWITCH에 없거나 RAW dt가 틀리면 그 달 분배가 수익률 구간에서 빠진다.
sw = dict(re.findall(r'"(\w+)":"(\d+-\d+)"', (re.search(r"const DT_SWITCH = \{(.*?)\};", h) or ["", ""])[1]))
ym = lambda k: tuple(map(int, k.split("-")))
dt_bad = []
for dt, codes in groups.items():
    for c in codes:
        for d, *_ in alltb.get(c, []):
            if d < "2026/01":
                continue
            key = (int(d[2:4]), int(d[5:7]))
            want = dt if c not in sw else ("월중" if key >= ym(sw[c]) else "월말")
            got = "월중" if int(d[8:10]) <= 20 else "월말"
            if got != want:
                dt_bad.append((c, d, got, want))
# DT_SWITCH는 월말→월중 전환 종목만 담는다 → RAW dt는 전환 후 주기(월중)여야 한다 (위 대조는 이 종목의 RAW dt를 보지 않음)
sw_bad = [c for c in sw if c not in groups["월중"]]
dt_ok = not dt_bad and not sw_bad

def block(name):  # index.html의 const 블록 본문
    i = h.index(f"const {name} = {{")
    return h[i:h.index("\n};", i)]
raws = [json.loads(l.strip().rstrip(",")) for l in raw.splitlines() if l.strip().startswith("[\"")]
names = {x[4]: x[5] for x in raws}

# 신규상장 등록 대조 (2027-01-02 추가): 올해 상장 종목의 RAW pr1(상장일 종가)이 비면 화면이 추정값으로 조용히 메우고,
# NEW_LISTINGS에 없으면 올해 수익률이 빈 칸이 된다. 2026년에 34종이 이 상태로 남아 있었다.
listing = load("listing.json")["data"]
nl = set(re.findall(r'"(\w{6})":\s*\{', block("NEW_LISTINGS")))
new_bad = []
for x in raws:
    if str(listing.get(x[4], "")).startswith(f"20{yy}"):
        miss = [t for t, bad in (("RAW pr1(상장일 종가) 빈 값", x[15] is None), ("NEW_LISTINGS 누락", x[4] not in nl)) if bad]
        if miss:
            new_bad.append((x[4], listing[x[4]], "·".join(miss)))
no_listing = [x[4] for x in raws if x[4] not in listing]
new_ok = not new_bad and not no_listing

# 분배금 대조 (2027-01-02 추가): 트래커(search-etf) 월 분배금 vs tax-base(ETF CHECK) 월 합계.
# 다르면 어느 쪽도 자동 정본이 아니다 → FunETF·SEIBRO로 확인한 값을 scripts/dist_confirmed.json에 적는다.
confirmed = {c: v for c, v in json.load(open(rp("scripts", "dist_confirmed.json"), encoding="utf-8")).items() if c[0] != "_"}
ov = {c: {k: None if v == "null" else float(v) for k, v in re.findall(r'"(\d+-\d+)":(null|[\d.]+)', b)}
      for c, b in re.findall(r'"(\w{6})":\{([^}]*)\}', block("ETF_DIST_OVERRIDE"))}
tb_m = {}
for c, recs in alltb.items():
    for rec in recs or []:
        if rec[1] is not None:
            k = f"{int(rec[0][2:4])}-{int(rec[0][5:7])}"
            tb_m[c, k] = tb_m.get((c, k), 0) + rec[1]
dist_bad, dist_warn, dist_n = [], [], 0
for c, months in ov.items():
    for k, v in months.items():
        t, conf = tb_m.get((c, k)), confirmed.get(c, {}).get(k)
        if conf:
            if v != conf["amount"]:
                dist_bad.append(f"{c} {k} 트래커 {v} / 확정값 {conf['amount']} → index.html을 확정값으로")
            if t is not None and abs(t - conf["amount"]) >= 0.5:
                dist_warn.append(f"{c} {k} tax-base {t} / 확정값 {conf['amount']} → tax-base 정정 필요(과표 합계가 달라짐)")
        elif t is not None:
            dist_n += 1
            if v is None or abs(t - v) >= 0.5:
                dist_bad.append(f"{c} {k} 트래커 {v} / ETF CHECK {t} → FunETF·SEIBRO 확인 후 dist_confirmed.json에 기록")
dist_ok = not dist_bad and dist_n > 0

# 상장폐지 후보 (경고만): 시총 50억 미만은 상장폐지 사유라 운용사 공지를 확인한다 (499150을 공지 3주 뒤에야 반영).
small = sorted((int(m), c) for c, m in re.findall(r'"(\w{6})":\[(\d+),', block("CURRENT_MARKET_CAP")) if int(m) < 50 and c in names)

print("=" * 60)
print(f"이번 사이클 (index.html 기준): {cyc}  |  curKey={curKey}  |  헤더 {hdrdate.group(0) if hdrdate else '?'}")
print("=" * 60)
print(f"{'✅' if dt_ok else '❌'} 배당 주기 대조  : 불일치 {len(dt_bad) + len(sw_bad)}건" + ("" if dt_ok else " → index.html RAW dt·DT_SWITCH 확인(일회성 분배면 사유 확인)"))
for x in dt_bad:
    print("     %s 배당락 %s 실제 %s / 트래커 %s" % x)
for c in sw_bad:
    print(f"     {c} DT_SWITCH(월말→월중) 종목인데 RAW dt가 월중이 아님")
def mark(ok): return "✅" if ok else "❌"
print(f"{mark(new_ok)} 신규상장 등록   : 20{yy}년 상장 {sum(str(listing.get(c, '')).startswith('20' + yy) for c in names)}종 중 누락 {len(new_bad)}종" + ("" if new_ok else " → KRX 상장일 종가를 RAW pr1에 넣고 NEW_LISTINGS에 등록"))
for x in new_bad:
    print("     %s 상장 %s %s" % x)
if no_listing:
    print(f"     listing.json에 상장일이 없는 종목: {no_listing} → 부가데이터(listing) 먼저 갱신")
print(f"{mark(dist_ok)} 분배금 대조     : {dist_n}건 대조 / 불일치 {len(dist_bad)}건")
for x in dist_bad:
    print("     " + x)
for x in dist_warn:
    print("     ⚠ " + x)
print(f"{'⚠' if small else '✅'} 시총 50억 미만  : {len(small)}종" + (" → 운용사 상장폐지 공지 확인" if small else ""))
for m, c in small:
    print(f"     {c} {names[c]} {m}억")

# index.html 자체
idx_ok = bool(hdrdate) and curKey and macro_latest
print(f"{mark(idx_ok)} index.html      : curKey {curKey} / 헤더 {cyc} {'/'.join(hdrdate.groups()) if hdrdate else '?'} / MACRO 최신 {macro_latest}")
# holdings
hf = hold["meta"].get("fetched")
print(f"{mark(bool(hf))} holdings.json   : meta.fetched = {hf}")
# 과표 (핵심)
print(f"{mark(tax_ok)} tax-base 과표   : 이번({cyc}) 최신 배당락일 = {active_latest}  → " + ("이번 사이클 반영됨" if tax_ok else "❌❌ 미갱신! 과표 수집(ETF CHECK D+1) 아직 안 됨"))
print(f"     ├ 월중 과표 최신: {mz[0]} ({mz[1]}종)   ├ 월말 과표 최신: {me[0]} ({me[1]}종)")
print(f"     └ tax-base _meta lastCycle={tb['_meta'].get('lastCycle')} / lastUpdate={tb['_meta'].get('lastUpdate')}")
# expense (KOFIA 시차 정상)
print(f"ℹ expense.json    : KOFIA {exp['meta'].get('basisLabel')} (basis {exp['meta'].get('basis')}) — KOFIA는 ~1개월 시차라 사이클과 달라도 정상. 새 월말분 뜨면 갱신")

# 페이지 로드 검증 (2026-11-17 추가): RAW 끝 쉼표 누락처럼 node --check로 안 잡히는 오류를 실제 평가·헤드리스 로드로 잡는다.
import subprocess, shutil, sys
page_ok = True
if shutil.which("node"):
    r = subprocess.run(["node", rp("scripts", "검증_페이지로드.mjs")], capture_output=True, text=True, encoding="utf-8")
    page_ok = r.returncode == 0
    print("-" * 60)
    print(f"{mark(page_ok)} 페이지 로드    : scripts/검증_페이지로드.mjs")
    print(chr(10).join("     " + l for l in (r.stdout + r.stderr).strip().splitlines() if not l.startswith("=")))
else:
    page_ok = False
    print("❌ node를 못 찾음 — scripts/검증_페이지로드.mjs를 직접 실행해 통과를 확인할 것")

print("-" * 60)
all_ok = tax_ok and page_ok and dt_ok and new_ok and dist_ok
if all_ok:
    print("→ 모든 사이클 데이터 반영됨. 커밋 진행 가능.")
elif not tax_ok:
    print("→ ❌ 과표가 이번 사이클로 갱신 안 됨. 커밋 전에 ETF CHECK 과표 수집 필요 (bulk_fetch 아님, Claude-in-Chrome 5탭 병렬).")
if not dt_ok:
    print("→ ❌ 배당 주기 대조 실패. 수익률 구간에서 분배금이 빠질 수 있으니 커밋 전에 고칠 것.")
if not new_ok:
    print("→ ❌ 신규상장 등록 누락. 올해 수익률이 빈 칸이거나 추정값으로 나오니 커밋 전에 채울 것.")
if not dist_ok:
    print("→ ❌ 분배금 불일치. 한쪽을 그냥 믿지 말고 FunETF·SEIBRO로 확인한 뒤 dist_confirmed.json에 적고 index.html을 맞출 것.")
if not page_ok:
    print("→ ❌ 페이지 로드 검증 실패. 커밋·push 금지, 원인(RAW 줄 끝 쉼표 등)을 고치거나 보고할 것.")
print("=" * 60)
sys.exit(0 if all_ok else 1)
