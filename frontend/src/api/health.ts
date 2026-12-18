export interface HealthStatus {
  status: string
  version: string
}

function isHealthStatus(value: unknown): value is HealthStatus {
  if (typeof value !== 'object' || value === null) return false
  const candidate = value as Record<string, unknown>
  return typeof candidate.status === 'string' && typeof candidate.version === 'string'
}

// Validates the response shape at runtime rather than trusting the type cast.
export async function fetchHealth(signal?: AbortSignal): Promise<HealthStatus> {
  const response = await fetch('/api/health', { signal, headers: { Accept: 'application/json' } })
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`)
  }
  const body: unknown = await response.json()
  if (!isHealthStatus(body)) {
    throw new Error('Unexpected health response shape')
  }
  return body
}
