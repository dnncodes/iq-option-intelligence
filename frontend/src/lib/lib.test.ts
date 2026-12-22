import { describe, expect, it } from 'vitest'
import type { HistoryEntry } from '../api/history'
import type { Instrument } from '../api/instruments'
import { instrument } from '../testing/fixtures'
import { assetOptions } from './assets'
import { displaySymbol, symbolMatches } from './symbol'
import { csvCell, entriesToCsv } from './csv'
import { expiryLabel, interval95, minutesAgo, NO_VALUE, pct, usd, utcClock, utcDateTime } from './format'
import { balance, gaugeLabel } from './gauge'
import { buildLadder, clampLevels, maxExposure } from './ladder'
import { hrefFor, parseRoute } from './route'
import { mostActive } from './watch'

describe('martingale ladder', () => {
  it('matches the design numbers for base $10, x2.5, 5 levels', () => {
    const rows = buildLadder(10, 2.5, 5)
    expect(rows.map((r) => r.stake)).toEqual([10, 25, 62.5, 156.25, 390.625, 976.5625])
    expect(usd(rows[4].stake)).toBe('$390.63')
    expect(usd(rows[4].cumulative)).toBe('$644.38')
    expect(usd(maxExposure(rows), 0)).toBe('$1,621')
    expect(usd(maxExposure(rows))).toBe('$1,620.94')
  })

  it('has levels + 1 rows and a cumulative column that is the running sum', () => {
    const rows = buildLadder(5, 2, 3)
    expect(rows).toHaveLength(4)
    expect(rows.map((r) => r.cumulative)).toEqual([5, 15, 35, 75])
  })

  it.each([
    [0, 2, 3], [-1, 2, 3], [Number.NaN, 2, 3], [10, 1, 3], [10, 0.5, 3],
    [10, 2, -1], [10, 2, 2.5], [10, 2, 9],
  ])('rejects invalid input (%s, %s, %s)', (base, mult, levels) => {
    expect(() => buildLadder(base, mult, levels)).toThrow(RangeError)
  })

  it('clamps stepper values into the supported range', () => {
    expect(clampLevels(0)).toBe(1)
    expect(clampLevels(99)).toBe(8)
    expect(clampLevels(4.9)).toBe(4)
  })
})

describe('csv export', () => {
  it('quotes commas, quotes and newlines', () => {
    expect(csvCell('a,b')).toBe('"a,b"')
    expect(csvCell('say "hi"')).toBe('"say ""hi"""')
    expect(csvCell('x\ny')).toBe('"x\ny"')
  })

  it('neutralises spreadsheet formulas', () => {
    expect(csvCell('=SUM(A1)')).toBe("'=SUM(A1)")
    expect(csvCell('@cmd')).toBe("'@cmd")
    expect(csvCell(-3)).toBe("'-3")
  })

  it('writes a header and one row per entry', () => {
    const e: HistoryEntry = { key: 'k', instrument_id: 1, symbol: 'EURUSD-op', strategy_id: 'strategy_1',
      time: '2026-12-20T14:00:00+00:00', expiry_seconds: 180, direction: 'BUY', outcome: 'WIN' }
    const lines = entriesToCsv([e]).trimEnd().split('\r\n')
    expect(lines[0]).toBe('time_utc,asset,direction,strategy,expiry,result')
    expect(lines[1]).toBe('2026-12-20T14:00:00+00:00,EUR/USD,BUY,strategy_1,3m,WIN')
    expect(entriesToCsv([]).trimEnd().split('\r\n')).toHaveLength(1)
  })
})

describe('formatting', () => {
  it('never turns a missing value into a number', () => {
    expect(pct(null)).toBe(NO_VALUE)
    expect(pct(undefined)).toBe(NO_VALUE)
    expect(pct(Number.NaN)).toBe(NO_VALUE)
    expect(interval95(null)).toBe(NO_VALUE)
    expect(utcClock(null)).toBe(NO_VALUE)
    expect(utcDateTime('not a date')).toBe(NO_VALUE)
    expect(minutesAgo(null)).toBe(NO_VALUE)
  })

  it('formats known values', () => {
    expect(pct(0.4969)).toBe('49.7%')
    expect(interval95([0.4935, 0.5003])).toBe('49.4% to 50.0%')
    expect(utcClock('2026-12-20T14:09:00+00:00')).toBe('14:09 UTC')
    expect(utcDateTime('2026-12-20T14:09:00+00:00')).toBe('2026-12-20 14:09 UTC')
    expect(expiryLabel(180)).toBe('3m')
    expect(expiryLabel(90)).toBe('90s')
    expect(minutesAgo(34)).toBe('34 min')
    expect(minutesAgo(180)).toBe('3.0 h')
  })
})

describe('routing', () => {
  it('defaults to the dashboard and recognises the history page', () => {
    expect(parseRoute('')).toBe('dashboard')
    expect(parseRoute('#/')).toBe('dashboard')
    expect(parseRoute('#/unknown')).toBe('dashboard')
    expect(parseRoute('#/history')).toBe('history')
    expect(parseRoute('#history')).toBe('history')
    expect(parseRoute('#/history?x=1')).toBe('history')
    expect(hrefFor('history')).toBe('#/history')
    expect(parseRoute(hrefFor('dashboard'))).toBe('dashboard')
  })
})

describe('gauge', () => {
  const base = { state: 'NO_CONSENSUS' as const, direction: null, buy: 0, sell: 0, neutral: 0,
    available: 0, total: 7, total_groups: 5, threshold: 5 }

  it('has no reading when no strategy produced a result', () => {
    expect(balance(base)).toBeNull()
    expect(gaugeLabel(base)).toBe('NO DATA')
  })

  it('maps the buy/sell balance to -1..1', () => {
    expect(balance({ ...base, available: 4, buy: 4 })).toBe(1)
    expect(balance({ ...base, available: 4, sell: 4 })).toBe(-1)
    expect(balance({ ...base, available: 4, buy: 2, sell: 2 })).toBe(0)
  })

  it('names a direction only on consensus', () => {
    expect(gaugeLabel({ ...base, available: 5, buy: 5, state: 'CONSENSUS', direction: 'BUY' })).toBe('BUY')
    expect(gaugeLabel({ ...base, available: 3, buy: 2, sell: 1 })).toBe('NEUTRAL')
  })
})

describe('asset options', () => {
  const inst = (id: number, symbol: string, enabled: number, suspended = 0): Instrument => ({
    instrument_id: id, canonical_symbol: symbol, display_name: symbol, category: 'UNVERIFIED',
    section: 'binary', enabled, is_suspended: suspended, name_hint: null, last_status: null,
    last_frames: null, last_scanned_at: null, last_distinct_closes: null,
  })
  const list = [inst(76, 'EURUSD-OTC', 1), inst(77, 'EURGBP-OTC', 1), inst(78, 'USDCHF-OTC', 1, 1),
    inst(1861, 'EURUSD-op', 0)]

  it('lists only enabled, unsuspended instruments when the selection is one of them', () => {
    expect(assetOptions(list, 76).map((o) => o.id)).toEqual([76, 77])
  })

  it('keeps a disabled selected asset visible and labels it', () => {
    const opts = assetOptions(list, 1861)
    expect(opts[0]).toEqual({ id: 1861, label: 'EUR/USD (disabled in catalogue)' })
    expect(opts.map((o) => o.id)).toEqual([1861, 76, 77])
  })

  it('falls back to the id before the list loads', () => {
    expect(assetOptions([], 1861)).toEqual([{ id: 1861, label: 'Asset 1861' }])
  })

  it('filters by the search text without dropping the selection', () => {
    // 76 does not match "gbp" but is selected, so it stays; 77 matches.
    expect(assetOptions(list, 76, 'gbp').map((o) => o.id)).toEqual([76, 77])
    expect(assetOptions(list, 1861, 'GBP').map((o) => o.id)).toEqual([1861, 77])
    expect(assetOptions(list, 77, 'zzz').map((o) => o.id)).toEqual([77])
  })
})

describe('most active assets', () => {
  const list = [
    instrument(1, 'AAA', { last_distinct_closes: 5 }),
    instrument(2, 'BBB', { last_distinct_closes: 30 }),
    instrument(3, 'CCC', { last_distinct_closes: 30 }),
    instrument(4, 'DDD', { last_distinct_closes: 99, enabled: 0 }),
    instrument(5, 'EEE', { last_distinct_closes: 99, is_suspended: 1 }),
    instrument(6, 'FFF', { last_distinct_closes: 99, last_status: 'SILENT' }),
    instrument(7, 'GGG', { last_distinct_closes: null }),
    instrument(8, 'HHH', { last_distinct_closes: 12 }),
  ]

  it('ranks live, enabled assets by distinct closes and breaks ties on symbol', () => {
    expect(mostActive(list).map((a) => a.canonical_symbol)).toEqual(['BBB', 'CCC', 'HHH', 'AAA'])
  })

  it('excludes disabled, suspended, silent and unscanned assets', () => {
    const ids = mostActive(list).map((a) => a.instrument_id)
    for (const excluded of [4, 5, 6, 7]) expect(ids).not.toContain(excluded)
  })

  it('caps the result and does not mutate its input', () => {
    const many = Array.from({ length: 9 }, (_, i) => instrument(i + 1, `S${i}`, { last_distinct_closes: i }))
    const copy = [...many]
    expect(mostActive(many)).toHaveLength(5)
    expect(mostActive(many, 2)).toHaveLength(2)
    expect(many).toEqual(copy)
  })
})

describe('platform symbol names', () => {
  it('writes currency pairs with a slash and the market in brackets', () => {
    expect(displaySymbol('EURUSD-OTC')).toBe('EUR/USD (OTC)')
    expect(displaySymbol('USDCOP-OTC')).toBe('USD/COP (OTC)')
    expect(displaySymbol('XAUUSD-OTC')).toBe('XAU/USD (OTC)')
    expect(displaySymbol('BTCUSD-op')).toBe('BTC/USD')
    expect(displaySymbol('SHIBUSD-OTC')).toBe('SHIB/USD (OTC)')
  })
  it('keeps names that already have a slash and names that are not pairs', () => {
    expect(displaySymbol('US30/JP225-OTC')).toBe('US30/JP225 (OTC)')
    expect(displaySymbol('AMZN/ALIBABA-OTC')).toBe('AMZN/ALIBABA (OTC)')
    expect(displaySymbol('UK100-OTC')).toBe('UK100 (OTC)')
    expect(displaySymbol('GOOGLE-OTC')).toBe('GOOGLE (OTC)')
    expect(displaySymbol('USNDAQ100-OTC')).toBe('USNDAQ100 (OTC)')
    expect(displaySymbol('USOUSD-OTC')).toBe('USOUSD (OTC)')
  })
  it('shows a dash when there is no symbol', () => {
    expect(displaySymbol(null)).toBe('—')
  })
  it('matches a search typed either way', () => {
    expect(symbolMatches('EURUSD-OTC', 'eur/usd')).toBe(true)
    expect(symbolMatches('EURUSD-OTC', 'EURUSD')).toBe(true)
    expect(symbolMatches('EURUSD-OTC', 'gbp')).toBe(false)
  })
})
