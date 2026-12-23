/**
 * The product-analytics seam (spec 7.9). M3 sends no events: privacy notice v1 does not
 * disclose them, so `track` is a no-op. M4 wires it to `POST /v1/events` together with the
 * notice change and re-consent that needs. Props must never hold personal data or order
 * contents (dish names, amounts, merchants).
 */
export function track(_name: string, _props?: Record<string, string | number | boolean>): void {
  // Deliberately empty until M4.
}
