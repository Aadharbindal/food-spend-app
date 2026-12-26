/**
 * The request's headers, plus the one that keeps its answer off the phone's disk. React Native's
 * HTTP client has a cache there which nothing in the app clears, so it would outlive a sign-out.
 * The client stores no answer to a request that says `no-store`, whatever the answer says.
 */
export function withNoStore(headers: HeadersInit | undefined): Headers {
  const all = new Headers(headers);
  all.set('Cache-Control', 'no-store');
  return all;
}
