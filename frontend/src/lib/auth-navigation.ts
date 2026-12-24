/** Full document navigation restores this tab's pinned session through the existing transport. */
export function navigateTo(path: "/" | "/search" | "/account" | "/login" | "/administration") {
  window.location.replace(path);
}
