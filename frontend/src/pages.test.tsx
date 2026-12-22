import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import App from './App'
import { ErrorBoundary } from './ui/ErrorBoundary'
import { dashboard, emittedOk, entry, history, instrument, json, mockApi, paperReport, UNAVAILABLE } from './testing/fixtures'

beforeEach(() => { window.location.hash = '' })
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('dashboard page', () => {
  it('renders live strategy results and labels everything that is missing', async () => {
    mockApi()
    render(<App />)
    await waitFor(() => expect(screen.getByTestId('feed-state').textContent).toContain('Live market feed'))
    expect(screen.getByTestId('card-strategy_1').textContent).toContain('BUY')
    expect(screen.getByTestId('card-strategy_2').textContent).toContain('not implemented')
    expect(screen.getByTestId('probability').textContent).toBe('Probability: not validated')
    expect(screen.getByText('NO SIGNAL')).toBeTruthy()
    expect(screen.getByTestId('opportunities').textContent).toContain('Not a payout ranking')
  })

  it('never shows a percentage next to a strategy or an unvalidated probability', async () => {
    mockApi({ '/api/emitted': () => json({ available: false, reason: 'no emitter output yet' }) })
    render(<App />)
    await waitFor(() => screen.getByTestId('card-strategy_1'))
    expect(within(screen.getByTestId('card-strategy_1')).queryByText(/%/)).toBeNull()
    expect(within(screen.getByTestId('final-signal')).queryByText(/%/)).toBeNull()
  })

  it('shows the emitter slot states beside the live results', async () => {
    mockApi()
    render(<App />)
    await waitFor(() => expect(screen.getByTestId('card-strategy_2').textContent).toContain('Legacy variant, not live'))
    expect(screen.getByTestId('card-strategy_2').textContent).toContain('not evaluated by the emitter')
    expect(screen.getByTestId('card-strategy_5').textContent).toContain('Not evaluated')
  })

  it('shows the candidate with its evidence and says why it is not actionable', async () => {
    mockApi()
    render(<App />)
    const panel = await waitFor(() => {
      const el = screen.getByTestId('candidate')
      expect(el.textContent).toContain('SELL')
      return el
    })
    expect(panel.textContent).toContain('49.7%')
    expect(panel.textContent).toContain('n 84,048')
    expect(panel.textContent).toContain('Not met')
    expect(panel.textContent).toContain('34 min · stale')
    expect(panel.textContent).toContain('Not computed')
    expect(panel.textContent).toContain('Why this is not a signal to act on')
    expect(panel.textContent).toContain('EUR/USD (OTC)')
  })

  it('says so when the emitter produced no candidate', async () => {
    mockApi({ '/api/emitted': () => json({ ...emittedOk, signal: null }) })
    render(<App />)
    await waitFor(() => expect(screen.getByTestId('no-candidate')).toBeTruthy())
  })

  it('reports an unavailable emitter without hiding the live dashboard', async () => {
    mockApi({ '/api/emitted': () => json({ available: false, reason: 'no emitter output yet' }) })
    render(<App />)
    await waitFor(() => expect(screen.getByTestId('emitted-unavailable').textContent).toContain('no emitter output'))
    expect(screen.getByTestId('card-strategy_1')).toBeTruthy()
  })

  it('shows a stale banner with the age', async () => {
    mockApi({ '/api/dashboard': () => json(dashboard({
      feed: { state: 'STALE', last_bar_at: null, age_seconds: 1400, stale_after_seconds: 60 } })) })
    render(<App />)
    await waitFor(() => expect(screen.getByTestId('stale-banner').textContent).toContain('1400s'))
  })

  it('shows a lower bound only when the API names that statistic, and withholds an unlabelled value', async () => {
    const withValue = (statistic: 'lower_95_bound' | null) => dashboard({
      final_signal: { direction: 'BUY', state: 'CONSENSUS', failed_gate: null, gates: [],
        probability: { value: 0.62, statistic, reason: 'r', strategy_1_decided: 900 } } })
    mockApi({ '/api/dashboard': () => json(withValue('lower_95_bound')) })
    const first = render(<App />)
    await waitFor(() => expect(screen.getByTestId('probability').textContent).toBe('Lower 95% bound: 62.0%'))
    first.unmount()
    mockApi({ '/api/dashboard': () => json(withValue(null)) })
    render(<App />)
    await waitFor(() => expect(screen.getByTestId('probability').textContent).toBe('Probability: not validated'))
    expect(screen.queryByText(/62/)).toBeNull()
  })

  it('reports a failed dashboard request instead of showing numbers', async () => {
    mockApi({ '/api/dashboard': () => new Response('x', { status: 500 }) })
    render(<App />)
    await waitFor(() => expect(screen.getByTestId('app-error').textContent).toContain('HTTP 500'))
    expect(screen.queryByTestId('card-strategy_1')).toBeNull()
  })

  it('clears the previous numbers when a later poll fails', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let calls = 0
    mockApi({ '/api/dashboard': () => (++calls === 1 ? json(dashboard()) : new Response('x', { status: 500 })) })
    render(<App />)
    await waitFor(() => expect(screen.getByTestId('card-strategy_1')).toBeTruthy())
    await act(async () => { vi.advanceTimersByTime(5000) })
    await waitFor(() => expect(screen.getByTestId('app-error')).toBeTruthy())
    expect(screen.queryByTestId('card-strategy_1')).toBeNull()
  })

  it('does not show the previous selection after the asset changes', async () => {
    mockApi({ '/api/instruments': () => json([{
      instrument_id: 76, canonical_symbol: 'EURUSD-OTC', display_name: 'x', category: 'UNVERIFIED',
      section: 'binary', enabled: 1, is_suspended: 0, name_hint: null, last_status: null,
      last_frames: null, last_scanned_at: null, last_distinct_closes: null }]) })
    render(<App />)
    await waitFor(() => screen.getByTestId('card-strategy_1'))
    const never = new Promise<Response>(() => {})
    vi.stubGlobal('fetch', vi.fn(async (url: string) => (url.startsWith('/api/dashboard') ? never : json([]))))
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Asset' }).querySelectorAll('option').length).toBe(2))
    fireEvent.change(screen.getByRole('combobox', { name: 'Asset' }), { target: { value: '76' } })
    await waitFor(() => expect(screen.queryByTestId('card-strategy_1')).toBeNull())
  })

  it('shows the most active assets with payout unavailable and selects one on request', async () => {
    mockApi({ '/api/instruments': () => json([
      instrument(76, 'EURUSD-OTC', { last_distinct_closes: 30 }),
      instrument(77, 'EURGBP-OTC', { last_distinct_closes: 20 }),
      instrument(1861, 'EURUSD-op', { enabled: 0, last_distinct_closes: 99 }),
    ]) })
    render(<App />)
    const panel = await waitFor(() => {
      const el = screen.getByTestId('opportunities')
      expect(within(el).getAllByRole('listitem')).toHaveLength(2)
      return el
    })
    expect(panel.textContent).toContain('payout unavailable')
    expect(panel.textContent).toContain('validation: not run')
    expect(panel.textContent).not.toMatch(/EUR\/USD(?! \(OTC\))/)
    expect(panel.textContent).not.toMatch(/\d+%/)
    fireEvent.click(within(panel).getAllByRole('button', { name: 'View analysis' })[1])
    await waitFor(() => expect((screen.getByRole('combobox', { name: 'Asset' }) as HTMLSelectElement).value).toBe('77'))
  })

  it('shows the shortcut row with a link to the paper account', async () => {
    mockApi()
    render(<App />)
    const group = await screen.findByRole('group', { name: 'Shortcuts' })
    expect(within(group).getByRole('link', { name: 'Signal history' }).getAttribute('href')).toBe('#/history')
    expect(within(group).getByRole('link', { name: 'Paper account' }).getAttribute('href')).toBe('#/history')
    expect(within(group).getByRole('status').textContent).toContain('live')
  })

  it('links to the history page', async () => {
    mockApi()
    render(<App />)
    const link = await screen.findByRole('link', { name: 'History' })
    expect(link.getAttribute('href')).toBe('#/history')
  })
})

describe('history page', () => {
  const open = () => { window.location.hash = '#/history'; render(<App />) }

  it('renders the empty state with every unavailable figure explained', async () => {
    mockApi()
    open()
    await waitFor(() => expect(screen.getByTestId('history-empty')).toBeTruthy())
    expect(screen.getByTestId('stat-signals').textContent).toContain('none logged')
    expect(screen.getByTestId('stat-winrate').textContent).toContain('not validated: 0 of 200 decided')
    expect(screen.getByText(UNAVAILABLE.paper_pnl)).toBeTruthy()
    expect(screen.getByText(UNAVAILABLE.profit_factor)).toBeTruthy()
    expect(screen.getByText(UNAVAILABLE.max_drawdown)).toBeTruthy()
    expect(screen.getByTestId('balance-empty').textContent).toBe(UNAVAILABLE.paper_balance)
    expect(screen.getByRole('button', { name: /Export CSV/ }).hasAttribute('disabled')).toBe(true)
  })

  it('keeps live trading locked and automation off', async () => {
    mockApi()
    open()
    const live = await screen.findByRole('button', { name: /Live · locked/ })
    expect(live.hasAttribute('disabled')).toBe(true)
    const auto = screen.getByRole('switch', { name: 'Auto-trade signals' }) as HTMLInputElement
    expect(auto.checked).toBe(false)
    expect(auto.disabled).toBe(true)
    expect(screen.getAllByText(/none \(by design\)/).length).toBeGreaterThan(0)
  })

  it('withholds the win rate below the sample floor even when decided trades exist', async () => {
    mockApi({ '/api/history': () => json(history({
      summary: { signals: 3, wins: 2, losses: 1, ties: 0, unresolved: 0, pending: 0, decided: 3,
        win_rate: 2 / 3, interval: [0.2, 0.94], min_decided: 200, validated: false },
      entries: [entry(3), entry(2), entry(1, 'LOSS')], total: 3 })) })
    open()
    await waitFor(() => expect(screen.getByTestId('stat-winrate').textContent).toContain('not validated: 3 of 200'))
    expect(screen.getByTestId('stat-winrate').textContent).not.toContain('66')
    expect(screen.getByTestId('history-table').textContent).toContain('EUR/USD')
  })

  it('shows the rate with its interval and n once validated', async () => {
    mockApi({ '/api/history': () => json(history({
      summary: { signals: 300, wins: 156, losses: 144, ties: 0, unresolved: 0, pending: 0, decided: 300,
        win_rate: 0.52, interval: [0.464, 0.575], min_decided: 200, validated: true },
      entries: [entry(1)], total: 300 })) })
    open()
    await waitFor(() => expect(screen.getByTestId('stat-winrate').textContent).toContain('52.0%'))
    expect(screen.getByTestId('stat-winrate').textContent).toContain('46.4% to 57.5%')
    expect(screen.getByTestId('stat-winrate').textContent).toContain('n 300')
  })

  it('lists entries newest first with numbering and placeholders for unrecorded columns', async () => {
    mockApi({ '/api/history': () => json(history({
      summary: { ...history().summary, signals: 2, decided: 1, wins: 1, win_rate: 1, interval: [0.2, 1] },
      entries: [entry(2, 'PENDING'), entry(1, 'WIN')], total: 2 })) })
    open()
    const table = await screen.findByTestId('history-table')
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(2)
    expect(rows[0].textContent).toContain('Pending')
    expect(rows[0].textContent?.startsWith('2')).toBe(true)
    expect(rows[1].textContent).toContain('Win')
    expect(within(rows[0]).getAllByText('—').length).toBe(5)
  })

  it('recomputes the ladder from the controls', async () => {
    mockApi()
    open()
    const ladder = await screen.findByTestId('ladder')
    expect(within(ladder).getAllByRole('row')).toHaveLength(7)
    expect(screen.getByTestId('stat-exposure').textContent).toContain('$1,621')
    fireEvent.click(screen.getByRole('button', { name: 'Fewer levels' }))
    expect(within(ladder).getAllByRole('row')).toHaveLength(6)
    fireEvent.click(screen.getByRole('button', { name: '2×' }))
    expect(screen.getByTestId('stat-exposure').textContent).toContain('$310')
    fireEvent.change(screen.getByLabelText('Base stake'), { target: { value: '20' } })
    expect(screen.getByTestId('stat-exposure').textContent).toContain('$620')
    fireEvent.change(screen.getByLabelText('Base stake'), { target: { value: '-5' } })
    expect(screen.getByTestId('stat-exposure').textContent).toContain('$620')
  })

  it('reports a failed history request', async () => {
    mockApi({ '/api/history': () => new Response('x', { status: 503 }) })
    open()
    await waitFor(() => expect(screen.getByTestId('app-error').textContent).toContain('HTTP 503'))
    expect(screen.queryByTestId('history-table')).toBeNull()
  })

  it('lists the strategy slots from the emitter and says when it is unavailable', async () => {
    mockApi()
    open()
    expect(await screen.findByText('Legacy variant')).toBeTruthy()
    cleanup()
    mockApi({ '/api/emitted': () => json({ available: false, reason: 'no emitter output yet' }) })
    open()
    expect(await screen.findByText('no emitter output yet')).toBeTruthy()
  })

  it('pages through the log', async () => {
    const fetchMock = mockApi({ '/api/history': () => json(history({
      summary: { ...history().summary, signals: 120 }, entries: [entry(1)], total: 120, limit: 50, offset: 0 })) })
    open()
    fireEvent.click(await screen.findByRole('button', { name: 'Older' }))
    await waitFor(() => expect(fetchMock.mock.calls.some((c) => String(c[0]).includes('offset=50'))).toBe(true))
  })

  it('links back to the dashboard', async () => {
    mockApi()
    open()
    const link = await screen.findByRole('link', { name: 'Dashboard' })
    expect(link.getAttribute('href')).toBe('#/')
    expect(screen.getByRole('link', { name: 'History' }).getAttribute('aria-current')).toBe('page')
  })
})

describe('strategy 1 evidence panel', () => {
  const perf = (decided: number, wins: number) => () => json({
    asset: 1861, expiration: '3m', strategy: 'strategy_1',
    summary: { decided, wins, losses: decided - wins, ties: 0, unresolved: 0,
      win_rate: decided ? wins / decided : null, interval: [0.207, 1] } })

  it('shows no win rate or interval from a single decided trade', async () => {
    mockApi({ '/api/performance': perf(1, 1) })
    render(<App />)
    const panel = (await screen.findByTestId('performance')).textContent ?? ''
    expect(panel).toContain('1 decided trades')
    expect(panel).toContain('Win rate withheld: 1 of 200')
    expect(panel).not.toContain('%')
  })

  it('shows the rate with its interval once the floor is reached', async () => {
    mockApi({ '/api/performance': perf(250, 130) })
    render(<App />)
    const panel = (await screen.findByTestId('performance')).textContent ?? ''
    expect(panel).toContain('Observed win rate 52.0%')
    expect(panel).not.toContain('withheld')
  })
})

describe('clock skew', () => {
  it('warns when this computer\'s clock is behind the feed, and stays quiet otherwise', async () => {
    const skewed = dashboard()
    skewed.feed = { ...skewed.feed, clock_skew_seconds: 240 }
    mockApi({ '/api/dashboard': () => json(skewed) })
    render(<App />)
    expect((await screen.findByTestId('clock-banner')).textContent).toContain('about 4 min behind')
    cleanup()
    mockApi()
    render(<App />)
    await screen.findByTestId('final-signal')
    expect(screen.queryByTestId('clock-banner')).toBeNull()
  })
})

describe('render errors', () => {
  it('shows a message and a reload button instead of a blank page', () => {
    const quiet = vi.spyOn(console, 'error').mockImplementation(() => {})
    const Broken = () => { throw new Error('boom') }
    render(<ErrorBoundary><Broken /></ErrorBoundary>)
    expect(screen.getByTestId('render-error').textContent).toContain('Something went wrong')
    expect(screen.getByRole('button', { name: 'Reload' })).toBeTruthy()
    quiet.mockRestore()
  })
})

describe('paper account on the history page', () => {
  const open = () => { window.location.hash = '#/history'; render(<App />) }

  it('says so plainly when no paper account exists yet', async () => {
    mockApi()
    open()
    const note = await screen.findByTestId('paper-unavailable')
    expect(note.textContent).toContain('No paper account yet')
  })

  it('shows the balance, the assumed payout and a win rate that is not validated', async () => {
    mockApi({ '/api/paper': () => json(paperReport()) })
    open()
    expect((await screen.findByTestId('paper-balance')).textContent).toContain('$10,080')
    expect(screen.getByTestId('paper-pnl').textContent).toContain('$80')
    expect(screen.getByTestId('paper-winrate').textContent).toContain('—')
    expect(screen.getByText(/not validated: 1 decided, 200 needed/)).toBeTruthy()
    expect(screen.getByText(/assumed, not verified/)).toBeTruthy()
  })

  it('shows a validated win rate with its interval only once the sample is large enough', async () => {
    const wide = { ...paperReport().overall, settled: 200, wins: 120, losses: 80, decided: 200,
      win_rate: 0.6, interval: [0.53, 0.66], validated: true }
    mockApi({ '/api/paper': () => json(paperReport({ overall: wide })) })
    open()
    const rate = (await screen.findByTestId('paper-winrate')).textContent ?? ''
    expect(rate).toContain('60.0%')
    expect(rate).toContain('95% 53.0% to 66.0% · n 200')
  })

  it('lists the trades with their pass-mark flag and result', async () => {
    mockApi({ '/api/paper': () => json(paperReport()) })
    open()
    const table = await screen.findByTestId('paper-trades')
    expect(table.textContent).toContain('strategy_5.td_reversal')
    expect(table.textContent).toContain('WIN')
  })

  it('reports a failed paper request without hiding the rest of the page', async () => {
    mockApi({ '/api/paper': () => new Response('x', { status: 500 }) })
    open()
    expect((await screen.findByTestId('paper-error')).textContent).toContain('Cannot load paper account')
    expect(await screen.findByTestId('history-empty')).toBeTruthy()
  })

  it('treats a malformed paper response as an error', async () => {
    mockApi({ '/api/paper': () => json({ available: true }) })
    open()
    expect(await screen.findByTestId('paper-error')).toBeTruthy()
  })

  it('does not show a paper P&L figure when no account exists', async () => {
    mockApi()
    open()
    await screen.findByTestId('paper-unavailable')
    expect(screen.queryByTestId('stat-paper-pnl')).toBeNull()
  })
})
