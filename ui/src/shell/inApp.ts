/**
 * Whether this page is shown in the desktop app's window rather than in a browser.
 *
 * The app sets the mark before any script of the page runs. Its window never leaves the app's own
 * server and opens no browser, so an outside address is shown there as text to copy.
 */
export function inApp(): boolean {
  return (window as { __physgateApp?: unknown }).__physgateApp === true;
}
