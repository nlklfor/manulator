// After login, the user goes back to the page they wanted to open
// (e.g. a share link), passed as /auth?next=/share/<token>.

// Any origin works here: it only lets `new URL` resolve the value the way a browser would.
// ".invalid" is a reserved domain, so it can never be a real site.
const APP_ORIGIN = "https://app.invalid";

// Returns `next` as a path inside this app, or "/" when it would leave the app.
// Checking the text itself is not enough: a browser removes tabs and new lines and treats
// "\" like "/", so "/<tab>/evil.com" or "/\evil.com" become "//evil.com", another site.
// `new URL` applies the same rules, so whatever points to another origin is refused.
export function safeNextPath(next: string | null | undefined): string {
  if (!next) return "/";
  let url: URL;
  try {
    url = new URL(next, APP_ORIGIN);
  } catch {
    return "/"; // not a valid address at all
  }
  if (url.origin !== APP_ORIGIN) return "/";
  return url.pathname + url.search + url.hash;
}

// The login page url that brings the user back to `path` afterwards
export function loginUrlFor(path: string): string {
  return path === "/" ? "/auth" : `/auth?next=${encodeURIComponent(path)}`;
}
