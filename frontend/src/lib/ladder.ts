// Martingale ladder: a plan, not a result. Given a base stake and a multiplier it lists what each
// level would stake after consecutive losses and the total at risk if every level lost.
// Pure arithmetic with no market data, so it can be shown even when nothing has been traded.

export const MULTIPLIERS = [2, 2.5, 3] as const
export type Multiplier = (typeof MULTIPLIERS)[number]
export const MIN_LEVELS = 1
export const MAX_LEVELS = 8
export const DEFAULT_BASE_STAKE = 10

export interface LadderRow {
  level: number
  stake: number
  cumulative: number
}

// `levels` is the number of doublings after the first stake, so the ladder has levels + 1 rows
// (level 0 is the base stake).
export function buildLadder(base: number, multiplier: number, levels: number): LadderRow[] {
  if (!Number.isFinite(base) || base <= 0) throw new RangeError('base stake must be positive')
  if (!Number.isFinite(multiplier) || multiplier <= 1) {
    throw new RangeError('multiplier must be greater than 1')
  }
  if (!Number.isInteger(levels) || levels < 0 || levels > MAX_LEVELS) {
    throw new RangeError(`levels must be an integer from 0 to ${MAX_LEVELS}`)
  }
  const rows: LadderRow[] = []
  let cumulative = 0
  for (let level = 0; level <= levels; level += 1) {
    const stake = base * multiplier ** level
    cumulative += stake
    rows.push({ level, stake, cumulative })
  }
  return rows
}

export const maxExposure = (rows: readonly LadderRow[]): number =>
  rows.length === 0 ? 0 : rows[rows.length - 1].cumulative

export const clampLevels = (n: number): number =>
  Math.min(MAX_LEVELS, Math.max(MIN_LEVELS, Math.trunc(n)))
