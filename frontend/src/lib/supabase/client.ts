import { createBrowserClient } from "@supabase/ssr"

const REQUEST_TIMEOUT_MS = 10_000

async function fetchWithTimeout(input: RequestInfo | URL, init?: RequestInit) {
  const controller = new AbortController()
  const upstreamSignal = init?.signal
  const forwardAbort = () => controller.abort(upstreamSignal?.reason)

  if (upstreamSignal?.aborted) {
    forwardAbort()
  } else {
    upstreamSignal?.addEventListener("abort", forwardAbort, { once: true })
  }

  const timeoutId = globalThis.setTimeout(() => {
    controller.abort(new DOMException("Authentication request timed out", "TimeoutError"))
  }, REQUEST_TIMEOUT_MS)

  try {
    return await fetch(input, { ...init, signal: controller.signal })
  } finally {
    globalThis.clearTimeout(timeoutId)
    upstreamSignal?.removeEventListener("abort", forwardAbort)
  }
}

export function createClient() {
  return createBrowserClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!,
    { global: { fetch: fetchWithTimeout } }
  )
}
