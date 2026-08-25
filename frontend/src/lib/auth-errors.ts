const NETWORK_ERROR_PATTERN = /abort|fetch|load failed|network|timeout|timed out/i

export const AUTH_UNAVAILABLE_MESSAGE =
  "Authentication service is unreachable. Check your internet connection or VPN, then try again."

export function getAuthErrorMessage(error: unknown): string {
  const message =
    error instanceof Error ? error.message : typeof error === "string" ? error : ""

  if (NETWORK_ERROR_PATTERN.test(message)) return AUTH_UNAVAILABLE_MESSAGE

  return message || "Authentication failed. Please try again."
}
