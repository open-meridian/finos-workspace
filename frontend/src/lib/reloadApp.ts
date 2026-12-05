/** Loads the app afresh at its home, reading everything again from the server. */
export function reloadApp(): void {
  window.location.assign("/app");
}
