/**
 * The per-request CSP nonce that Flask writes into <meta name="csp-nonce">.
 * Libraries that inject <style> tags (Radix's scroll lock, Motion) must use it,
 * because the CSP does not allow inline styles without it.
 */
export function readCspNonce(doc: Document = document): string | undefined {
  const value = doc.querySelector<HTMLMetaElement>('meta[name="csp-nonce"]')?.content;
  // In `vite dev` the placeholder is not replaced (and Vite's dev server sends no CSP).
  return value && value !== '__CSP_NONCE__' ? value : undefined;
}
