import type { Dashboard } from '../api/dashboard'

type Consensus = Dashboard['consensus']

// Balance of the available strategies: -1 when all say SELL, +1 when all say BUY, 0 when they
// split evenly or are all neutral. Null when no strategy produced a result: nothing to measure.
export function balance(c: Consensus): number | null {
  return c.available === 0 ? null : (c.buy - c.sell) / c.available
}

export function gaugeLabel(c: Consensus): string {
  if (c.state === 'CONSENSUS' && c.direction) return c.direction
  return c.available === 0 ? 'NO DATA' : 'NEUTRAL'
}
