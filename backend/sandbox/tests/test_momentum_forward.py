from datetime import date, datetime, time, timezone
import json
import subprocess

import numpy as np
import pandas as pd
import pytest

import momentum_forward as f
from momentum_12_1 import make_selectors
from basket_backtest import simulate_rebalanced
from prices import point_in_time_adv
from engines.cost_model import CostModel

REAL_GIT = f.git


class FakeRepo:
    """Configurable stand-in for the git calls the tool makes; anything else fails the test."""
    def reset(self):
        self.head = self.origin = 'a'*40
        self.branch, self.tracked, self.untracked = 'main', '', ''
        self.fail = set()      # git subcommands that raise CalledProcessError
        self.on_origin = {}    # repo-relative path -> committed text on origin/main
        return self

    def git(self, *args):
        cmd = args[0]
        if cmd in self.fail:
            raise subprocess.CalledProcessError(1, args)
        if args == ('rev-parse', 'HEAD'): return self.head
        if args == ('rev-parse', 'origin/main'): return self.origin
        if args[:3] == ('rev-list', '--left-right', '--count'): return '0\t0' if self.head == self.origin else '1\t0'
        if args == ('branch', '--show-current'): return self.branch
        if args[:2] == ('fetch', 'origin'): return ''
        if cmd == 'status': return self.tracked
        if cmd == 'ls-files': return self.untracked
        if cmd == 'ls-tree': return args[-1] if args[-1] in self.on_origin else ''
        if cmd == 'show': return self.on_origin[args[1].removeprefix('origin/main:')]
        pytest.fail(f'unmocked git: {args}')


REMOTE = FakeRepo()


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(f, 'ROOT', tmp_path)
    monkeypatch.setattr(f, 'FORWARD', tmp_path/'research/momentum/forward')
    monkeypatch.setattr(f, 'SNAPSHOTS', tmp_path/'data_snapshots/momentum-forward')
    monkeypatch.setattr(f, 'UNIVERSE', tmp_path/'universe.txt')
    f.FORWARD.mkdir(parents=True)
    f.UNIVERSE.write_text('\n'.join(f'N{i:02d}' for i in range(51)))
    (f.FORWARD/'nse_holidays.txt').write_text('# synthetic only\n2026-01-01\n2027-01-02\n2028-01-01\n')
    monkeypatch.setattr(f, 'git', REMOTE.reset().git)
    monkeypatch.setattr(f, 'gh', lambda *args: pytest.fail('unmocked GitHub request'))
    monkeypatch.setattr(f.yf, 'download', lambda *args, **kw: pytest.fail('network in synthetic test'))


def panel():
    index = pd.bdate_range('2025-09-01', '2027-02-02')
    prices = 100*np.exp(np.arange(len(index))[:, None] * np.linspace(.0001, .001, 51))
    c = pd.DataFrame(prices, index=index, columns=[f'N{i:02d}' for i in range(51)])
    return pd.concat({'Open': c*1.002, 'High': c*1.01, 'Low': c*.99,
                      'Close': c, 'Volume': c*0+200000.}, axis=1)


def at(d, hour=16):
    return datetime.combine(d, time(hour), f.IST)


def log(bars, day):
    return f.log_month(day, bars.loc[:str(day)], {}, now=at(day))


def receipt(month, stamp, on_origin=True):
    payload = f.encoded({'commit_sha': 'a'*40, 'published_at_utc': stamp.isoformat()})
    (f.FORWARD/f'{month}.receipt.json').write_bytes(payload)
    if on_origin:
        REMOTE.on_origin[f'research/momentum/forward/{month}.receipt.json'] = payload.decode()


@pytest.mark.parametrize('day', [date(2026,11,16), date(2026,11,27)])
def test_mid_month_refused(day):
    with pytest.raises(ValueError, match='month-end'):
        log(panel(), day)
    assert not list(f.FORWARD.glob('2026-*.json'))


def test_later_session_refused():
    with pytest.raises(ValueError, match='newest session'):
        f.log_month(date(2026,11,30), panel().loc[:'2026-12-01'], {}, now=at(date(2026,11,30)))


def test_close_time_and_missing_year_refused():
    bars=panel()
    with pytest.raises(ValueError, match='15:30'):
        f.log_month(date(2026,11,30), bars.loc[:'2026-11-30'], {}, now=at(date(2026,11,30),15))
    (f.FORWARD/'nse_holidays.txt').write_text('2025-01-01\n')
    with pytest.raises(ValueError, match='no NSE holiday'):
        log(bars,date(2026,11,30))


def test_december_log_needs_next_years_holidays():
    bars=panel()
    (f.FORWARD/'nse_holidays.txt').write_text('2026-01-26\n')
    with pytest.raises(ValueError, match='no NSE holiday entries for 2027'):
        log(bars,date(2026,12,31))
    (f.FORWARD/'nse_holidays.txt').write_text('2026-01-26\n2027-01-01\n')
    assert f.read(log(bars,date(2026,12,31)))['execution_session']=='2027-01-04'


def test_last_weekday_holiday_allows_earlier_month_end():
    (f.FORWARD/'nse_holidays.txt').write_text('2026-11-30\n')
    p=log(panel(),date(2026,11,27))
    assert f.read(p)['execution_session']=='2026-12-01'


def test_selection_matches_runner_and_exclusive_create():
    bars=panel(); d=date(2026,11,30)
    path=log(bars,d); original=path.read_bytes()
    snap=f.load_snapshot('2026-11',f.read(path))
    b,m,info=make_selectors(snap['Close'],snap['Volume'])
    names=info(d)['eligible_set']; rec=f.read(path)
    assert rec['basket']==b(snap['Close'],d,names)
    assert rec['benchmark']==m(snap['Close'],d,names)
    assert len(rec['signals'])==51
    with pytest.raises(FileExistsError):
        log(bars,d)
    assert path.read_bytes()==original
    assert len((f.FORWARD/'MANIFEST.jsonl').read_text().splitlines())==1


@pytest.mark.parametrize('carried', [False,True])
def test_three_month_mark_matches_simulator_to_1e12(monkeypatch,carried):
    bars=panel(); dates=[date(2026,11,30),date(2026,12,31),date(2027,1,29)]
    if carried:
        bars.loc['2027-01-01',('Open','N49')]=np.nan
        bars.loc['2027-01-01',('Close','N49')]=np.nan
    monkeypatch.setattr(f,'remote_log',lambda *_: datetime(2026,11,30,tzinfo=timezone.utc))
    for d in dates:
        rec=f.read(log(bars,d)); month=rec['month']; ex=date.fromisoformat(rec['execution_session'])
        receipt(month,at(d))
        state=f.mark_month(month,bars.loc[:str(ex)],now=at(ex))
    b,m,_=make_selectors(bars['Close'],bars['Volume'])
    history=point_in_time_adv(bars['Close'],bars['Volume'],[d.date() for d in bars.index])
    for side,sel in [('basket',b),('benchmark',m)]:
        sim=simulate_rebalanced(bars['Close'],bars['Open'],{d:history[d] for d in dates},dates,
                                cost_model=CostModel(brokerage_per_trade=0),budget=f.BUDGET,spread_bps=30,
                                select=sel,prior_close_carry=True,held_adv_history=history)
        got=[r['period_returns'][side] for r in state['months'][:-1]]
        assert got==pytest.approx(sim['period_returns'],abs=1e-12,rel=0)
        assert state['accounts'][side]['equity']==pytest.approx(sim['final_equity'],rel=1e-12)
        if carried:
            assert state['months'][1][side]['carried_names']==['N49']
            assert state['months'][2][side]['amendment_3_counts']['held_adv_fallback']==1
    original=(f.FORWARD/'state.json').read_bytes()
    f.mark_month('2027-01',pd.DataFrame())
    assert (f.FORWARD/'state.json').read_bytes()==original
    f.report()
    assert 'IR' not in (f.FORWARD/'REPORT.md').read_text()


@pytest.mark.parametrize('stamp,late', [('2026-12-01T03:44:59+00:00',False),('2026-12-01T03:45:00+00:00',True),('2026-12-01T03:45:01+00:00',True)])
def test_receipt_timestamp_decides_lateness_not_commit_time(monkeypatch,stamp,late):
    rec=f.read(log(panel(),date(2026,11,30)))
    receipt('2026-11',datetime.fromisoformat(stamp))
    monkeypatch.setattr(f,'remote_log',lambda *_: datetime(2026,12,5,tzinfo=timezone.utc))
    assert f.is_late('2026-11',rec) is late


def test_missing_receipt_on_origin_is_late(monkeypatch):
    rec=f.read(log(panel(),date(2026,11,30)))
    assert f.is_late('2026-11',rec)                      # fetch succeeded, no receipt on origin/main
    receipt('2026-11',at(date(2026,11,30)),on_origin=False)
    assert f.is_late('2026-11',rec)                      # a receipt only in the working tree does not count


def test_late_log_excludes_following_period_not_preceding(monkeypatch):
    bars=panel()
    monkeypatch.setattr(f,'remote_log',lambda *_: datetime(2026,11,30,tzinfo=timezone.utc))
    for d in [date(2026,11,30),date(2026,12,31),date(2027,1,29)]:
        rec=f.read(log(bars,d)); ex=date.fromisoformat(rec['execution_session'])
        if rec['month']!='2026-12': receipt(rec['month'],at(d))
        state=f.mark_month(rec['month'],bars.loc[:str(ex)],now=at(ex))
    assert state['months'][0]['period_returns'] is not None
    assert state['months'][1]['late'] is True
    assert state['months'][1]['period_returns'] is None
    assert state['months'][2]['basket']['costs']>0


def test_mark_rejects_revised_snapshot_and_wrong_execution(monkeypatch):
    bars=panel(); rec=f.read(log(bars,date(2026,11,30)))
    with pytest.raises(ValueError,match='fresh next session'):
        f.mark_month('2026-11',bars.loc[:'2026-11-30'],now=at(date(2026,12,1)))
    p=f.SNAPSHOTS/'2026-11.csv'; p.write_bytes(p.read_bytes()+b'\n')
    with pytest.raises(ValueError,match='hash mismatch'):
        f.mark_month('2026-11',bars.loc[:'2026-12-01'],now=at(date(2026,12,1)))
    assert not (f.FORWARD/'state.json').exists()


def mock_publication(monkeypatch,fail_push=False,fail_confirmation=False):
    calls=[]; tracked=set(); committed={}; pushed={}
    def git(*args):
        calls.append(args)
        if args[0]=='branch': return 'main'
        if args[0] in ('diff','fetch','status','rev-list'): return ''
        if args[0]=='rev-parse': return 'a'*40   # HEAD == origin/main for the guard
        if args[0]=='ls-files': return '' if '--others' in args else (args[-1] if args[-1] in tracked else '')
        if args[0]=='ls-tree':
            store = pushed if args[2]=='origin/main' else committed
            return args[-1] if args[-1] in store else ''
        if args[0]=='cat-file':
            rev, rel = args[2].split(':', 1)
            return (pushed if rev=='origin/main' else committed)[rel]
        if args[0]=='add': tracked.update(args[2:]); return ''
        if args[0]=='commit':
            for p in args[args.index('--')+1:]: committed[p]=(f.ROOT/p).read_text()
            return ''
        if args[0]=='show': return committed[args[1].removeprefix('HEAD:')]
        if args[0]=='log': return '' if '--name-only' in args else 'a'*40
        if args[0]=='push':
            if fail_push: raise subprocess.CalledProcessError(1,args)
            pushed.update(committed)
            return ''
        pytest.fail(str(args))
    monkeypatch.setattr(f,'git',git)
    def remote(*_):
        if fail_confirmation: raise ValueError('confirmation failed')
        return datetime(2026,11,30,12,tzinfo=timezone.utc)
    monkeypatch.setattr(f,'remote_log',remote)
    return calls


def test_publish_retries_only_publication_and_never_rewrites_log(monkeypatch):
    path=log(panel(),date(2026,11,30)); original=path.read_bytes()
    mock_publication(monkeypatch,fail_push=True)
    with pytest.raises(RuntimeError,match='--publish'):
        f.publish('2026-11')
    assert not (f.FORWARD/'2026-11.receipt.json').exists()
    calls=mock_publication(monkeypatch)
    assert f.main(['log','--publish','2026-11'])==0
    assert path.read_bytes()==original
    assert f.read(f.FORWARD/'2026-11.receipt.json')['published_at_utc']=='2026-11-30T12:00:00+00:00'
    assert len([x for x in calls if x[0]=='push'])==2
    for call in [x for x in calls if x[0]=='commit']:
        assert '--only' in call


def test_confirmation_failure_leaves_no_receipt(monkeypatch):
    log(panel(),date(2026,11,30))
    mock_publication(monkeypatch,fail_confirmation=True)
    with pytest.raises(RuntimeError,match='confirmation failed'): f.publish('2026-11')
    assert not (f.FORWARD/'2026-11.receipt.json').exists()


@pytest.mark.parametrize('valid', [17,18,24])
def test_final_report_only_at_fixed_end_and_minimum_18(valid):
    rows=[]; month='2026-11'
    for i in range(25):
        stats={'costs':1.,'turnover':.1,'invested_fraction':.995}
        rows.append({'month':month,'late':i<24-valid,'period_returns':None if i<24-valid or i==24 else {'basket':.02,'benchmark':.01,'active':.01+i*.0001},
                     'basket':stats,'benchmark':stats,'eligible_count':50})
        month=f.next_month(month)
    (f.FORWARD/'state.json').write_bytes(f.encoded({'months':rows}))
    f.report(); text=(f.FORWARD/'REPORT.md').read_text()
    assert ('IR:' in text)==(valid>=18)
    assert f'missed: {24-valid}' in text
    if valid>=18: assert 'consistent with the backtest' in text


def test_remote_confirmation_checks_server_date_ancestry_and_payload(monkeypatch):
    import base64
    path=log(panel(),date(2026,11,30)); commit='a'*40
    monkeypatch.setattr(f,'repo_name',lambda:'owner/repo')
    calls=[]
    def gh(*args):
        calls.append(args)
        endpoint=args[-1]
        if '/commits/' in endpoint:
            return 'HTTP/2 200 OK\nDate: Mon, 30 Nov 2026 12:00:00 GMT\n\n'+json.dumps({'sha':commit})
        if '/compare/' in endpoint: return json.dumps({'status':'ahead'})
        return json.dumps({'encoding':'base64','content':base64.b64encode(path.read_bytes()).decode()})
    monkeypatch.setattr(f,'gh',gh)
    assert f.remote_log(commit,path)==datetime(2026,11,30,12,tzinfo=timezone.utc)
    assert len(calls)==3


def test_fetch_shape_and_420_day_start_without_network(monkeypatch):
    calls=[]
    raw=panel().xs('N00',axis=1,level=1).iloc[-2:]
    def download(symbol,**kwargs): calls.append((symbol,kwargs)); return raw.copy()
    monkeypatch.setattr(f.yf,'download',download)
    monkeypatch.setattr(f,'utcnow',lambda:datetime(2027,2,3,tzinfo=timezone.utc))
    bars,missing=f.fetch_bars(date(2027,1,29),['N00','N01','N02'])
    assert missing=={} and bars['Close'].shape==(2,3)
    assert all(kw['start']=='2025-12-05' and kw['auto_adjust'] is True for _,kw in calls)
    assert [s for s,_ in calls]==['N00.NS','N01.NS','N02.NS']


def test_failed_receipt_push_recovers_committed_receipt_without_rewriting_month(monkeypatch):
    path=log(panel(),date(2026,11,30)); original=path.read_bytes()
    mock_publication(monkeypatch)
    original_git=f.git
    pushes=[]
    def git(*args):
        if args[0]=='push':
            pushes.append(args)
            if len(pushes)==2: raise subprocess.CalledProcessError(1,args)
        return original_git(*args)
    monkeypatch.setattr(f,'git',git)
    with pytest.raises(RuntimeError,match='publication failed'): f.publish('2026-11')
    assert not (f.FORWARD/'2026-11.receipt.json').exists()
    f.publish('2026-11')
    assert path.read_bytes()==original
    assert f.read(f.FORWARD/'2026-11.receipt.json')['published_at_utc']=='2026-11-30T12:00:00+00:00'


def test_mark_uses_frozen_history_even_when_fresh_provider_revises_it(monkeypatch):
    bars=panel(); d=date(2026,11,30); rec=f.read(log(bars,d))
    receipt('2026-11',at(d))
    monkeypatch.setattr(f,'remote_log',lambda *_: at(d))
    fresh=bars.loc[:'2026-12-01'].copy()
    fresh.loc[:'2026-11-30',:]*=2
    state=f.mark_month('2026-11',fresh,now=at(date(2026,12,1)))
    c,o,v=bars['Close'],bars['Open'],bars['Volume']
    b,_,_=make_selectors(c,v)
    expected=simulate_rebalanced(c,o,point_in_time_adv(c,v,[d]),[d],select=b,
                                  cost_model=CostModel(brokerage_per_trade=0),budget=f.BUDGET,
                                  spread_bps=30,prior_close_carry=True)
    assert state['accounts']['basket']['equity']==pytest.approx(expected['final_equity'],rel=1e-12)


def test_refuses_out_of_order_mark_and_unrelated_publication(monkeypatch):
    with pytest.raises(ValueError,match='mark 2026-11 first'):
        f.mark_month('2026-12',pd.DataFrame())
    monkeypatch.setattr(f,'git',lambda *args: 'main' if args[0]=='branch' else 'unrelated.py')
    with pytest.raises(ValueError,match='unrelated'):
        f.publication_guard('2026-11')


def march(bars, dates, monkeypatch, on_time=True):
    """Log and mark each month-end in `dates` against `bars`; returns the final state."""
    monkeypatch.setattr(f, 'remote_log', lambda *_: datetime(2026, 11, 30, tzinfo=timezone.utc))
    for i, d in enumerate(dates):
        b = bars[i] if isinstance(bars, list) else bars   # a list gives each month its own fetch
        rec = f.read(log(b, d)); ex = date.fromisoformat(rec['execution_session'])
        receipt(rec['month'], at(d) if on_time else at(ex, 10))
        state = f.mark_month(rec['month'], b.loc[:str(ex)], now=at(ex))
    return state


# ---- Amendment 2 A: corrected impact units reach the forward mark ----

def test_a_forward_mark_costs_use_corrected_impact(monkeypatch):
    bars = panel(); d = date(2026, 11, 30)
    state = march(bars, [d], monkeypatch)
    ex = date.fromisoformat(state['months'][0]['execution_session'])
    history = point_in_time_adv(bars['Close'], bars['Volume'], [d])[d]
    for side in ('basket', 'benchmark'):
        expected = 0.0
        for sym, qty in state['accounts'][side]['holdings'].items():
            n = qty * bars['Open'].at[pd.Timestamp(ex), sym]   # inception: every leg is a buy
            expected += .0015 * (n / history[sym]) ** .5 * n + .003 / 2 * n
        assert state['months'][0][side]['costs'] == pytest.approx(expected, rel=1e-9)


# ---- Amendment 2 B: quantities restated into the current fetch's basis ----

MONTHS = [date(2026, 11, 30), date(2026, 12, 31), date(2027, 1, 29)]


def split(bars, sym):
    """What an auto-adjusted fetch looks like after a 2-for-1 split: whole history halves, volume doubles."""
    out = bars.copy()
    for field in ('Open', 'High', 'Low', 'Close'):
        out[(field, sym)] = out[(field, sym)] * .5
    out[('Volume', sym)] = out[('Volume', sym)] * 2
    return out


def restart():
    import shutil
    shutil.rmtree(f.FORWARD); shutil.rmtree(f.SNAPSHOTS, ignore_errors=True)
    f.FORWARD.mkdir(parents=True)
    (f.FORWARD/'nse_holidays.txt').write_text('# synthetic only\n2026-01-01\n2027-01-02\n2028-01-01\n')
    REMOTE.on_origin.clear()


@pytest.mark.parametrize('split_month', [1, 2])  # 1: Dec mark restates via the close anchor; 2: Jan mark via the stored open
def test_b_split_between_marks_keeps_economic_value(monkeypatch, split_month):
    base = panel()
    control = march(base, MONTHS, monkeypatch)
    common = set.intersection(*(set(f.read(f.FORWARD/f'{m}.json')['basket']) for m in ('2026-11', '2026-12', '2027-01')))
    assert common
    sym = sorted(common)[0]
    restart()
    s = split(base, sym)
    got = march([base] * split_month + [s] * (3 - split_month), MONTHS, monkeypatch)
    for side in ('basket', 'benchmark'):
        assert got['accounts'][side]['equity'] == pytest.approx(control['accounts'][side]['equity'], rel=1e-9)
        assert got['accounts'][side]['holdings'][sym] == pytest.approx(2 * control['accounts'][side]['holdings'][sym], rel=1e-9)
        for a, b in zip(got['months'], control['months']):
            assert a[side]['costs'] == pytest.approx(b[side]['costs'], rel=1e-9)
            if a['period_returns']:
                assert a['period_returns'][side] == pytest.approx(b['period_returns'][side], abs=1e-12)


def test_b_marks_store_execution_open_for_every_held_name(monkeypatch):
    bars = panel()
    state = march(bars, MONTHS[:1], monkeypatch)
    ex = pd.Timestamp(state['months'][0]['execution_session'])
    for side in ('basket', 'benchmark'):
        held = state['accounts'][side]['holdings']
        assert held
        for sym, item in state['inputs'][side].items():
            if sym in held:
                assert item['open'] == bars['Open'].at[ex, sym] and item['open_date'] == ex.date().isoformat()
            else:
                assert 'open' not in item and 'open_date' not in item


@pytest.mark.parametrize('anchor', ['open', 'close'])
def test_b_anchor_is_stored_open_when_present_else_stored_close(monkeypatch, anchor):
    base = panel()
    control = march(base, MONTHS, monkeypatch)
    sym = sorted(control['accounts']['basket']['holdings'])[0]
    restart()
    s = split(base, sym)
    state = march([base, base], MONTHS[:2], monkeypatch)
    for side in ('basket', 'benchmark'):
        for item in state['inputs'][side].values():
            if anchor == 'open':
                item['close'] = 1e9      # a wrong close must be ignored while an open is stored
            else:
                item.pop('open', None); item.pop('open_date', None)
    (f.FORWARD/'state.json').write_bytes(f.encoded(state))
    got = march_one(s, MONTHS[2], monkeypatch)
    for side in ('basket', 'benchmark'):
        assert got['accounts'][side]['equity'] == pytest.approx(control['accounts'][side]['equity'], rel=1e-9)


def march_one(bars, d, monkeypatch, **kwargs):
    path = f.FORWARD/f'{d:%Y-%m}.json'   # a refused mark leaves its log in place; reuse it on retry
    rec = f.read(path if path.exists() else log(bars, d)); ex = date.fromisoformat(rec['execution_session'])
    receipt(rec['month'], at(d))
    return f.mark_month(rec['month'], bars.loc[:str(ex)], now=at(ex), **kwargs)


def test_b_refuses_when_anchor_or_anchor_session_missing(monkeypatch):
    bars = panel()
    march(bars, MONTHS[:1], monkeypatch)
    path = f.FORWARD/'state.json'; original = path.read_bytes()
    state = json.loads(original)
    sym = sorted(state['accounts']['basket']['holdings'])[0]
    for key in ('open', 'open_date', 'close'):
        del state['inputs']['basket'][sym][key]
    path.write_bytes(f.encoded(state))
    stored = path.read_bytes()
    with pytest.raises(ValueError, match=f'no stored anchor.*{sym}'):
        march_one(bars, MONTHS[1], monkeypatch)
    assert path.read_bytes() == stored
    path.write_bytes(original)
    gap = bars.copy(); gap.loc['2026-12-01', ('Open', sym)] = np.nan   # the stored-open session is absent from the new fetch
    with pytest.raises(ValueError, match=f'anchor session.*{sym}'):
        march_one(gap, MONTHS[1], monkeypatch)
    assert path.read_bytes() == original


# ---- Amendment 2 C: lateness from origin/main; check failures refuse, never "late" ----

def origin_receipt(month, stamp):
    REMOTE.on_origin[f'research/momentum/forward/{month}.receipt.json'] = f.encoded(
        {'commit_sha': 'a'*40, 'published_at_utc': stamp.isoformat()}).decode()


def test_c_lateness_reads_origin_main_not_working_tree(monkeypatch):
    d = date(2026, 11, 30); rec = f.read(log(panel(), d))
    monkeypatch.setattr(f, 'remote_log', lambda *_: None)
    on_time, late = at(d), at(date(2026, 12, 1), 10)
    receipt('2026-11', on_time, on_origin=False); origin_receipt('2026-11', late)
    assert f.is_late('2026-11', rec) is True             # working tree says on time, origin/main says late
    receipt('2026-11', late, on_origin=False); origin_receipt('2026-11', on_time)
    assert f.is_late('2026-11', rec) is False            # and the other way round


@pytest.mark.parametrize('failing', ['fetch', 'ls-tree', 'show'])
def test_c_git_failure_while_checking_refuses_and_writes_nothing(monkeypatch, failing):
    bars = panel(); d = date(2026, 11, 30); rec = f.read(log(bars, d)); receipt('2026-11', at(d))
    monkeypatch.setattr(f, 'remote_log', lambda *_: None)
    REMOTE.fail.add(failing)
    with pytest.raises(subprocess.CalledProcessError):
        f.is_late('2026-11', rec)
    with pytest.raises(subprocess.CalledProcessError):
        f.mark_month('2026-11', bars.loc[:'2026-12-01'], now=at(date(2026, 12, 1)))
    assert not (f.FORWARD/'state.json').exists()
    REMOTE.fail.clear()                                  # retry after the outage works
    assert f.mark_month('2026-11', bars.loc[:'2026-12-01'], now=at(date(2026, 12, 1)))['months'][0]['late'] is False


def test_c_github_api_failure_refuses_and_writes_nothing(monkeypatch):
    bars = panel(); d = date(2026, 11, 30); rec = f.read(log(bars, d)); receipt('2026-11', at(d))
    def down(*_): raise subprocess.CalledProcessError(1, ['gh'])
    monkeypatch.setattr(f, 'remote_log', down)
    with pytest.raises(subprocess.CalledProcessError):
        f.mark_month('2026-11', bars.loc[:'2026-12-01'], now=at(date(2026, 12, 1)))
    assert not (f.FORWARD/'state.json').exists()


def test_c_malformed_receipt_on_origin_refuses(monkeypatch):
    bars = panel(); d = date(2026, 11, 30); rec = f.read(log(bars, d))
    REMOTE.on_origin['research/momentum/forward/2026-11.receipt.json'] = '{}'
    with pytest.raises(ValueError, match='malformed receipt'):
        f.is_late('2026-11', rec)


# ---- Amendment 2 D: a failed download is not a missing open ----

def test_d_failed_download_of_target_or_held_name_refuses_and_writes_nothing(monkeypatch):
    bars = panel(); d = date(2026, 11, 30)
    target = f.read(log(bars, d))['basket'][0]
    with pytest.raises(ValueError, match=f'download failed.*{target}'):
        march_one(bars, d, monkeypatch, unavailable={target: 'timeout'})
    assert not (f.FORWARD/'state.json').exists()
    monkeypatch.setattr(f, 'remote_log', lambda *_: at(d))
    state = march_one(bars, d, monkeypatch, unavailable={'NOT_IN_UNIVERSE': 'timeout'})   # irrelevant names do not block
    assert state['months'][0]['month'] == '2026-11'
    held = sorted(state['accounts']['basket']['holdings'])[0]
    original = (f.FORWARD/'state.json').read_bytes()
    with pytest.raises(ValueError, match=f'download failed.*{held}'):
        march_one(bars, MONTHS[1], monkeypatch, unavailable={held: 'timeout'})
    assert (f.FORWARD/'state.json').read_bytes() == original


def test_d_successful_fetch_without_execution_bar_is_still_a_carried_missing_open(monkeypatch):
    bars = panel()
    bars.loc['2027-01-01', [('Open', 'N49'), ('Close', 'N49')]] = np.nan   # fetch worked, no bar that session
    state = march(bars, MONTHS[:2], monkeypatch)
    assert state['months'][1]['basket']['carried_names'] == ['N49']


# ---- Amendment 2 E: mark preconditions equal log's, and the commit is recorded ----

@pytest.mark.parametrize('attr,value,match', [
    ('branch', 'feature', 'must run on main'),
    ('origin', 'b'*40, 'not up to date'),
    ('tracked', ' M backend/experiments/basket_backtest.py', 'tracked changes'),
    ('untracked', 'backend/scratch.py', 'untracked files'),
    ('untracked', 'research/momentum/notes.txt', 'untracked files')])
def test_e_mark_refuses_unless_repo_is_clean_main_at_origin(monkeypatch, attr, value, match):
    bars = panel(); d = date(2026, 11, 30); log(bars, d); receipt('2026-11', at(d))
    monkeypatch.setattr(f, 'remote_log', lambda *_: at(d))
    setattr(REMOTE, attr, value)
    with pytest.raises(ValueError, match=match):
        f.mark_month('2026-11', bars.loc[:'2026-12-01'], now=at(date(2026, 12, 1)))
    assert not (f.FORWARD/'state.json').exists()


def test_e_mark_fetch_failure_refuses_and_commit_is_recorded(monkeypatch):
    bars = panel(); d = date(2026, 11, 30); log(bars, d); receipt('2026-11', at(d))
    monkeypatch.setattr(f, 'remote_log', lambda *_: at(d))
    REMOTE.fail.add('fetch')
    with pytest.raises(subprocess.CalledProcessError):
        f.mark_month('2026-11', bars.loc[:'2026-12-01'], now=at(date(2026, 12, 1)))
    REMOTE.fail.clear(); REMOTE.head = REMOTE.origin = 'c'*40
    state = f.mark_month('2026-11', bars.loc[:'2026-12-01'], now=at(date(2026, 12, 1)))
    assert state['months'][0]['mark_commit'] == 'c'*40


# ---- Amendment 2 F: interrupted writes stop log and mark, and nothing is deleted ----

def leftover(kind):
    name, text = {'state-tmp': ('state.json.tmp', '{"acc'), 'manifest-tmp': ('MANIFEST.jsonl.tmp', ''),
                  'month-tmp': ('2026-11.json.tmp', '{"mon'), 'partial-month': ('2026-11.json', '{"month": "2026-11", "as_o')}[kind]
    (f.FORWARD/name).write_text(text)
    return f.FORWARD/name, text


@pytest.mark.parametrize('kind', ['state-tmp', 'manifest-tmp', 'month-tmp', 'partial-month'])
def test_f_log_and_mark_refuse_naming_the_file_and_delete_nothing(monkeypatch, kind):
    bars = panel(); d = date(2026, 11, 30)
    path, text = leftover(kind)
    before = sorted(p.name for p in f.FORWARD.iterdir())
    with pytest.raises(ValueError, match=path.name):
        log(bars, d)
    with pytest.raises(ValueError, match=path.name):
        f.mark_month('2026-11', bars.loc[:'2026-12-01'], now=at(date(2026, 12, 1)))
    with pytest.raises(ValueError, match=path.name):
        f.publish('2026-11')
    assert path.read_text() == text and sorted(p.name for p in f.FORWARD.iterdir()) == before
    assert not f.SNAPSHOTS.exists()


def test_f_complete_month_files_and_receipts_are_not_interruptions(monkeypatch):
    bars = panel(); log(bars, date(2026, 11, 30)); receipt('2026-11', at(date(2026, 11, 30)))
    f.interrupted_writes()


# ---- Amendment 2 G: next-year holiday check on every date the search reaches ----

def test_g_rollover_beyond_as_of_plus_one_needs_next_years_holidays():
    bars = panel().loc[:'2026-12-30']
    (f.FORWARD/'nse_holidays.txt').write_text('2026-01-26\n2026-12-31\n')   # 31 Dec closed, nothing for 2027
    with pytest.raises(ValueError, match='no NSE holiday entries for 2027'):
        f.log_month(date(2026, 12, 30), bars, {}, now=at(date(2026, 12, 30)))
    assert not list(f.FORWARD.glob('2026-*.json'))
    (f.FORWARD/'nse_holidays.txt').write_text('2026-01-26\n2026-12-31\n2027-01-01\n')
    assert f.read(f.log_month(date(2026, 12, 30), bars, {}, now=at(date(2026, 12, 30))))['execution_session'] == '2027-01-04'


# ---- log uses the same guard as mark ----

MONTH_FILES = ['research/momentum/forward/2026-11.json', 'research/momentum/forward/2026-11.receipt.json',
               'research/momentum/forward/MANIFEST.jsonl']


@pytest.mark.parametrize('attr,value,match', [
    ('branch', 'feature', 'on main'),
    ('origin', 'b'*40, 'not up to date'),
    ('tracked', ' M backend/experiments/basket_backtest.py', 'tracked changes'),
    ('untracked', 'backend/scratch.py', 'untracked files'),
    ('untracked', 'research/momentum/notes.txt', 'untracked files')])
def test_log_publish_refuses_unless_repo_is_clean_main_at_origin(attr, value, match):
    log(panel(), date(2026, 11, 30))
    setattr(REMOTE, attr, value)
    with pytest.raises(ValueError, match=match):
        f.publish('2026-11')
    assert f.main(['log', '--publish', '2026-11']) == 1
    assert not (f.FORWARD/'2026-11.receipt.json').exists()


def test_log_checks_the_guard_before_the_download():
    REMOTE.origin = 'b'*40   # a download would hit the fixture's network trap
    assert f.main(['log', '--as-of', '2026-11-30']) == 1
    assert not list(f.FORWARD.glob('2026-*.json'))


def test_guard_allows_only_the_months_own_files():
    f.mark_guard(allowed=MONTH_FILES)
    REMOTE.tracked = ' M research/momentum/forward/MANIFEST.jsonl'
    REMOTE.untracked = '\n'.join(MONTH_FILES[:2])
    assert f.mark_guard(allowed=MONTH_FILES) == 'a'*40
    REMOTE.untracked += '\nresearch/momentum/forward/2026-12.json'
    with pytest.raises(ValueError, match='untracked files'):
        f.mark_guard(allowed=MONTH_FILES)
    REMOTE.untracked = ''
    REMOTE.tracked += '\n M backend/experiments/momentum_forward.py'
    with pytest.raises(ValueError, match='tracked changes'):
        f.mark_guard(allowed=MONTH_FILES)


def test_publish_rechecks_the_guard_before_committing(monkeypatch):
    log(panel(), date(2026, 11, 30))
    calls = mock_publication(monkeypatch)
    guards = []
    monkeypatch.setattr(f, 'mark_guard', lambda allowed=(), **kw: guards.append([x[0] for x in calls]) or 'a'*40)
    f.publish('2026-11')
    assert len(guards) == 2 and 'commit' not in guards[1] and 'add' not in guards[1]


# ---- Real temporary git repo tests for publishing (Amendment 3) ----

def _run_git(cwd, *args):
    return subprocess.check_output(['git', *args], cwd=cwd, text=True)


def _install_hook(path, script):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(script)
    path.chmod(0o755)


@pytest.fixture
def real_repo(tmp_path, monkeypatch):
    """Real git working tree + local bare origin; fakes only GitHub API and prices."""
    origin = tmp_path / 'origin.git'
    work = tmp_path / 'work'
    _run_git(tmp_path, 'init', '--bare', '--initial-branch=main', str(origin))
    _run_git(tmp_path, 'clone', str(origin), str(work))
    _run_git(work, 'config', 'user.name', 'Test User')
    _run_git(work, 'config', 'user.email', 'test@example.com')
    _run_git(work, 'config', 'commit.gpgsign', 'false')

    monkeypatch.setattr(f, 'ROOT', work)
    monkeypatch.setattr(f, 'FORWARD', work / 'research/momentum/forward')
    monkeypatch.setattr(f, 'SNAPSHOTS', work / 'data_snapshots/momentum-forward')
    monkeypatch.setattr(f, 'UNIVERSE', work / 'universe.txt')
    monkeypatch.setattr(f, 'git', REAL_GIT)

    f.FORWARD.mkdir(parents=True)
    (work / 'backend').mkdir(parents=True)
    f.UNIVERSE.write_text('\n'.join(f'N{i:02d}' for i in range(51)))
    (f.FORWARD / 'nse_holidays.txt').write_text('# synthetic only\n2026-01-01\n2027-01-02\n2028-01-01\n')
    # Seed a tracked MANIFEST.jsonl so logging 2026-11 or 2026-12 modifies a tracked file (unstaged " M").
    (f.FORWARD / 'MANIFEST.jsonl').write_text(
        json.dumps({'month': '2026-10', 'sha256': '0'*64, 'snapshot': 'data_snapshots/momentum-forward/2026-10.csv'},
                   sort_keys=True) + '\n'
    )
    (work / 'backend/tracked.txt').write_text('initial\n')
    (work / '.gitignore').write_text('data_snapshots/momentum-forward/\n')
    _run_git(work, 'add', '.')
    _run_git(work, 'commit', '-m', 'seed repo')
    _run_git(work, 'push', '-u', 'origin', 'main')

    monkeypatch.setattr(f, 'repo_name', lambda: 'owner/repo')

    def fake_gh(*args):
        import base64
        endpoint = args[-1]
        if '/commits/' in endpoint:
            sha = endpoint.rsplit('/', 1)[-1]
            resolved = _run_git(origin, 'rev-parse', '--verify', f'{sha}^{{commit}}').strip()
            msg = _run_git(origin, 'log', '-1', '--format=%s', resolved).strip()
            date_hdr = 'Mon, 30 Nov 2026 16:33:00 GMT' if '2026-11' in msg else 'Thu, 31 Dec 2026 16:33:00 GMT'
            return f'HTTP/2 200 OK\nDate: {date_hdr}\n\n' + json.dumps({'sha': resolved})
        if '/compare/' in endpoint:
            spec = endpoint.rsplit('/', 1)[-1]
            commit, branch = spec.split('...', 1)
            rc = subprocess.run(['git', 'merge-base', '--is-ancestor', commit, branch], cwd=origin).returncode
            head = _run_git(origin, 'rev-parse', branch).strip()
            status = 'identical' if commit == head else ('ahead' if rc == 0 else 'diverged')
            return json.dumps({'status': status})
        if '/contents/' in endpoint:
            rel, ref = endpoint.split('/contents/', 1)[1].split('?ref=', 1)
            raw = subprocess.check_output(['git', 'show', f'{ref}:{rel}'], cwd=origin)
            return json.dumps({'encoding': 'base64', 'content': base64.b64encode(raw).decode()})
        pytest.fail(f'unmocked gh: {args}')

    monkeypatch.setattr(f, 'gh', fake_gh)
    return work, origin


def _commit_subjects(repo):
    return _run_git(repo, 'log', '--format=%s', 'main').splitlines()


def test_real_git_log_then_publish_with_unstaged_manifest(real_repo):
    work, origin = real_repo
    path = log(panel(), date(2026, 12, 31))
    original = path.read_bytes()
    # Confirm MANIFEST.jsonl is modified and unstaged (leading space in porcelain output).
    porcelain = _run_git(work, 'status', '--porcelain', '--untracked-files=no')
    assert porcelain.startswith(' M research/momentum/forward/MANIFEST.jsonl')

    f.publish('2026-12')

    assert path.read_bytes() == original
    assert _run_git(work, 'rev-parse', 'HEAD') == _run_git(origin, 'rev-parse', 'main')
    assert _run_git(work, 'status', '--porcelain') == ''
    subjects = _commit_subjects(origin)
    assert subjects.count('momentum: log 2026-12') == 1
    assert subjects.count('momentum: publication receipt 2026-12') == 1


def test_real_git_publish_retry_after_log_push_failure(real_repo):
    work, origin = real_repo
    path = log(panel(), date(2026, 12, 31))
    original = path.read_bytes()
    hook = origin / 'hooks/pre-receive'
    _install_hook(hook, '#!/bin/sh\nexit 1\n')

    with pytest.raises(RuntimeError, match='--publish'):
        f.publish('2026-12')
    assert not (f.FORWARD / '2026-12.receipt.json').exists()
    assert _run_git(work, 'rev-list', '--count', 'origin/main..HEAD').strip() == '1'

    hook.unlink()
    f.publish('2026-12')

    assert path.read_bytes() == original
    assert (f.FORWARD / '2026-12.receipt.json').exists()
    assert _run_git(work, 'rev-parse', 'HEAD') == _run_git(origin, 'rev-parse', 'main')
    assert _run_git(work, 'status', '--porcelain') == ''
    subjects = _commit_subjects(origin)
    assert subjects.count('momentum: log 2026-12') == 1
    assert subjects.count('momentum: publication receipt 2026-12') == 1


def test_real_git_publish_retry_after_receipt_push_failure(real_repo):
    work, origin = real_repo
    path = log(panel(), date(2026, 12, 31))
    original = path.read_bytes()
    marker = origin / 'pushed_once'
    hook = origin / 'hooks/pre-receive'
    _install_hook(hook, f'#!/bin/sh\nif [ -f "{marker}" ]; then exit 1; fi\ntouch "{marker}"\nexit 0\n')

    with pytest.raises(RuntimeError, match='--publish'):
        f.publish('2026-12')
    assert not (f.FORWARD / '2026-12.receipt.json').exists()
    assert _run_git(work, 'rev-list', '--count', 'origin/main..HEAD').strip() == '1'

    hook.unlink()
    f.publish('2026-12')

    assert path.read_bytes() == original
    assert (f.FORWARD / '2026-12.receipt.json').exists()
    assert _run_git(work, 'rev-parse', 'HEAD') == _run_git(origin, 'rev-parse', 'main')
    assert _run_git(work, 'status', '--porcelain') == ''
    subjects = _commit_subjects(origin)
    assert subjects.count('momentum: log 2026-12') == 1
    assert subjects.count('momentum: publication receipt 2026-12') == 1


def test_real_git_publish_retry_after_log_commit_failure(real_repo):
    work, origin = real_repo
    path = log(panel(), date(2026, 12, 31))
    original = path.read_bytes()
    hook = work / '.git/hooks/pre-commit'
    _install_hook(hook, '#!/bin/sh\nexit 1\n')

    with pytest.raises(RuntimeError, match='--publish'):
        f.publish('2026-12')

    hook.unlink()
    f.publish('2026-12')

    assert path.read_bytes() == original
    assert (f.FORWARD / '2026-12.receipt.json').exists()
    assert _run_git(work, 'rev-parse', 'HEAD') == _run_git(origin, 'rev-parse', 'main')
    assert _run_git(work, 'status', '--porcelain') == ''
    subjects = _commit_subjects(origin)
    assert subjects.count('momentum: log 2026-12') == 1
    assert subjects.count('momentum: publication receipt 2026-12') == 1


def test_real_git_publish_retry_after_receipt_commit_failure(real_repo):
    work, origin = real_repo
    path = log(panel(), date(2026, 12, 31))
    original = path.read_bytes()
    marker = work / '.git/committed_once'
    hook = work / '.git/hooks/pre-commit'
    _install_hook(hook, f'#!/bin/sh\nif [ -f "{marker}" ]; then exit 1; fi\ntouch "{marker}"\nexit 0\n')

    with pytest.raises(RuntimeError, match='--publish'):
        f.publish('2026-12')
    assert not (f.FORWARD / '2026-12.receipt.json').exists()

    hook.unlink()
    f.publish('2026-12')

    assert path.read_bytes() == original
    assert (f.FORWARD / '2026-12.receipt.json').exists()
    assert _run_git(work, 'rev-parse', 'HEAD') == _run_git(origin, 'rev-parse', 'main')
    assert _run_git(work, 'status', '--porcelain') == ''
    subjects = _commit_subjects(origin)
    assert subjects.count('momentum: log 2026-12') == 1
    assert subjects.count('momentum: publication receipt 2026-12') == 1


def test_real_git_porcelain_handles_spaces_quotes_and_renames(real_repo):
    work, _ = real_repo
    # File with spaces and quotes in name
    weird = work / 'backend/dir with space' / 'my "quoted" file.txt'
    weird.parent.mkdir(parents=True)
    weird.write_text('v1\n')
    _run_git(work, 'add', '--', str(weird))
    _run_git(work, 'commit', '-m', 'add weird path')
    _run_git(work, 'push', 'origin', 'main')

    log(panel(), date(2026, 12, 31))
    weird.write_text('v2\n')
    with pytest.raises(ValueError, match=r'my "quoted" file\.txt'):
        f.publish('2026-12')

    _run_git(work, 'checkout', '--', str(weird))
    # Staged rename from an unrelated path onto an allowed path: only checking rename origin catches it.
    _run_git(work, 'mv', '-f', str(weird), str(f.FORWARD / 'MANIFEST.jsonl'))
    with pytest.raises(ValueError, match=r'my "quoted" file\.txt'):
        f.publish('2026-12')


def test_real_git_publish_still_refuses_disallowed_states(real_repo, tmp_path):
    work, origin = real_repo
    log(panel(), date(2026, 12, 31))

    # 1. Another changed tracked file
    (work / 'backend/tracked.txt').write_text('dirty\n')
    with pytest.raises(ValueError, match='tracked changes'):
        f.publish('2026-12')
    _run_git(work, 'checkout', '--', 'backend/tracked.txt')

    # 2. Untracked file under backend/
    scratch = work / 'backend/scratch.py'
    scratch.write_text('# temp\n')
    with pytest.raises(ValueError, match='untracked files'):
        f.publish('2026-12')
    scratch.unlink()

    # 3. Unrelated extra commit ahead of origin/main (even if reverted in a follow-up commit)
    base = _run_git(work, 'rev-parse', 'HEAD').strip()
    (work / 'backend/tracked.txt').write_text('extra\n')
    _run_git(work, 'add', 'backend/tracked.txt')
    _run_git(work, 'commit', '-m', 'unrelated')
    (work / 'backend/tracked.txt').write_text('initial\n')
    _run_git(work, 'add', 'backend/tracked.txt')
    _run_git(work, 'commit', '-m', 'revert unrelated')
    with pytest.raises(ValueError, match='unrelated|not up to date'):
        f.publish('2026-12')
    _run_git(work, 'reset', '--hard', base)

    # Re-create log after reset
    if not (f.FORWARD / '2026-12.json').exists():
        log(panel(), date(2026, 12, 31))

    # 4. Behind origin/main
    peer = tmp_path / 'peer'
    _run_git(tmp_path, 'clone', str(origin), str(peer))
    _run_git(peer, 'config', 'user.name', 'Peer')
    _run_git(peer, 'config', 'user.email', 'peer@example.com')
    _run_git(peer, 'config', 'commit.gpgsign', 'false')
    (peer / 'backend/tracked.txt').write_text('from peer\n')
    _run_git(peer, 'add', 'backend/tracked.txt')
    _run_git(peer, 'commit', '-m', 'peer commit')
    _run_git(peer, 'push', 'origin', 'main')

    with pytest.raises(ValueError, match='not up to date|behind|diverged'):
        f.publish('2026-12')

    # 5. Diverged from origin/main (local allowed commit + peer commit on origin)
    _run_git(work, 'add', 'research/momentum/forward/2026-12.json', 'research/momentum/forward/MANIFEST.jsonl')
    _run_git(work, 'commit', '-m', 'momentum: log 2026-12')
    with pytest.raises(ValueError, match='not up to date|behind|diverged'):
        f.publish('2026-12')


def test_real_git_mark_and_log_keep_strict_guard(real_repo):
    work, origin = real_repo
    bars = panel()
    log(bars, date(2026, 11, 30))
    # Commit locally without pushing: HEAD is ahead of origin/main with only allowed files.
    _run_git(work, 'add', 'research/momentum/forward/2026-11.json', 'research/momentum/forward/MANIFEST.jsonl')
    _run_git(work, 'commit', '-m', 'momentum: log 2026-11')

    # Strict guard (used by log --as-of and mark) still refuses ahead HEAD.
    with pytest.raises(ValueError, match='not up to date'):
        f.mark_guard()
    with pytest.raises(ValueError, match='not up to date'):
        f.mark_month('2026-11', bars.loc[:'2026-12-01'], now=at(date(2026, 12, 1)))
    assert not (f.FORWARD / 'state.json').exists()

    # Once published and synced with origin/main, mark works unchanged.
    f.publish('2026-11')
    state = f.mark_month('2026-11', bars.loc[:'2026-12-01'], now=at(date(2026, 12, 1)))
    assert state['months'][0]['month'] == '2026-11'
    assert state['months'][0]['late'] is False


def _origin_refs(origin):
    return _run_git(origin, 'show-ref')


def test_real_git_refuses_locally_committed_edit_to_published_log(real_repo):
    work, origin = real_repo
    path = log(panel(), date(2026, 12, 31))
    f.publish('2026-12')
    refs_before = _origin_refs(origin)

    rec = f.read(path)
    rec['basket'] = list(reversed(rec['basket']))
    path.write_bytes(f.encoded(rec))
    _run_git(work, 'add', str(path.relative_to(work)))
    _run_git(work, 'commit', '-m', 'tamper published log')

    with pytest.raises(ValueError, match='origin/main'):
        f.publish('2026-12')
    assert _origin_refs(origin) == refs_before


def test_real_git_refuses_modified_older_manifest_line_or_bad_sha(real_repo):
    work, origin = real_repo
    log(panel(), date(2026, 12, 31))
    refs_before = _origin_refs(origin)
    head_before = _run_git(work, 'rev-parse', 'HEAD')
    manifest = f.FORWARD / 'MANIFEST.jsonl'
    original = manifest.read_bytes()

    # Alter older month's line in MANIFEST.jsonl
    manifest.write_bytes(original.replace(b'0'*64, b'f'*64, 1))
    with pytest.raises(ValueError, match='MANIFEST'):
        f.publish('2026-12')
    assert _origin_refs(origin) == refs_before
    assert _run_git(work, 'rev-parse', 'HEAD') == head_before

    # Wrong sha256 on the new month's line
    lines = original.splitlines(keepends=True)
    bad = json.loads(lines[-1].decode())
    bad['sha256'] = '1' * 64
    manifest.write_bytes(b''.join(lines[:-1]) + (json.dumps(bad, sort_keys=True) + '\n').encode())
    with pytest.raises(ValueError, match='MANIFEST|bars_sha256'):
        f.publish('2026-12')
    assert _origin_refs(origin) == refs_before
    assert _run_git(work, 'rev-parse', 'HEAD') == head_before


def test_real_git_refuses_locally_committed_edit_or_delete_of_published_receipt(real_repo):
    work, origin = real_repo
    log(panel(), date(2026, 12, 31))
    f.publish('2026-12')
    refs_before = _origin_refs(origin)
    base = _run_git(work, 'rev-parse', 'HEAD').strip()
    rcpt = f.FORWARD / '2026-12.receipt.json'

    # Locally committed edit to published receipt
    data = f.read(rcpt)
    data['published_at_utc'] = '2026-12-31T00:00:00+00:00'
    rcpt.write_bytes(f.encoded(data))
    _run_git(work, 'add', str(rcpt.relative_to(work)))
    _run_git(work, 'commit', '-m', 'tamper receipt')
    with pytest.raises(ValueError, match='origin/main'):
        f.publish('2026-12')
    assert _origin_refs(origin) == refs_before

    # Locally committed deletion of published receipt
    _run_git(work, 'reset', '--hard', base)
    _run_git(work, 'rm', str(rcpt.relative_to(work)))
    _run_git(work, 'commit', '-m', 'delete receipt')
    with pytest.raises(ValueError, match='origin/main'):
        f.publish('2026-12')
    assert _origin_refs(origin) == refs_before


def test_real_git_refuses_commit_and_revert_of_published_log_or_receipt(real_repo):
    work, origin = real_repo
    path = log(panel(), date(2026, 12, 31))
    f.publish('2026-12')
    refs_before = _origin_refs(origin)
    base = _run_git(work, 'rev-parse', 'HEAD').strip()
    rcpt = f.FORWARD / '2026-12.receipt.json'

    for target in (path, rcpt):
        _run_git(work, 'reset', '--hard', base)
        orig = target.read_bytes()
        target.write_bytes(orig + b' ')
        _run_git(work, 'add', str(target.relative_to(work)))
        _run_git(work, 'commit', '-m', 'edit published')
        target.write_bytes(orig)
        _run_git(work, 'add', str(target.relative_to(work)))
        _run_git(work, 'commit', '-m', 'revert published')
        with pytest.raises(ValueError, match='origin/main'):
            f.publish('2026-12')
        assert _origin_refs(origin) == refs_before


def test_real_git_first_month_without_origin_manifest_publishes(real_repo):
    work, origin = real_repo
    _run_git(work, 'rm', 'research/momentum/forward/MANIFEST.jsonl')
    _run_git(work, 'commit', '-m', 'remove seed manifest')
    _run_git(work, 'push', 'origin', 'main')

    log(panel(), date(2026, 11, 30))
    f.publish('2026-11')

    assert _run_git(work, 'rev-parse', 'HEAD') == _run_git(origin, 'rev-parse', 'main')
    assert _run_git(work, 'status', '--porcelain') == ''
    subjects = _commit_subjects(origin)
    assert subjects.count('momentum: log 2026-11') == 1
    assert subjects.count('momentum: publication receipt 2026-11') == 1


def test_real_git_publishing_already_published_month_twice_changes_nothing(real_repo):
    work, origin = real_repo
    log(panel(), date(2026, 12, 31))
    f.publish('2026-12')
    refs_before = _origin_refs(origin)
    head_before = _run_git(work, 'rev-parse', 'HEAD')
    subjects_before = _commit_subjects(origin)

    f.publish('2026-12')
    assert _origin_refs(origin) == refs_before
    assert _run_git(work, 'rev-parse', 'HEAD') == head_before
    assert _commit_subjects(origin) == subjects_before

    # Receipt missing only from working tree is restored without new commits or pushes
    rcpt = f.FORWARD / '2026-12.receipt.json'
    rcpt_bytes = rcpt.read_bytes()
    rcpt.unlink()
    f.publish('2026-12')
    assert rcpt.read_bytes() == rcpt_bytes
    assert _origin_refs(origin) == refs_before
    assert _run_git(work, 'rev-parse', 'HEAD') == head_before
