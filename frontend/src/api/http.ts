// Shared by every API client. Responses are validated at runtime: a body that does not match
// the expected shape is an error, never partial data.

export const isObj = (v: unknown): v is Record<string, unknown> =>
  typeof v === 'object' && v !== null && !Array.isArray(v)
export const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)
export const isStr = (v: unknown): v is string => typeof v === 'string'
export const isStrOrNull = (v: unknown): v is string | null => v === null || isStr(v)
export const isNumOrNull = (v: unknown): v is number | null => v === null || isNum(v)

export async function getJson(path: string, signal?: AbortSignal): Promise<unknown> {
  const response = await fetch(path, { signal, headers: { Accept: 'application/json' } })
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  return response.json()
}
