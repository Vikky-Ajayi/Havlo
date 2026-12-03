// The £29 full-report price, 3-31 December 2026 UK time (no summer time then,
// so UK time is UTC), for pages shown before there's a lead. A lead's own price
// comes from the backend. Keep in step with app/services/year_end_offer.py,
// which is what's charged.
const STARTS_AT = Date.UTC(2026, 11, 3);
const ENDS_AT = Date.UTC(2027, 0, 1);
const PRICE = 29;

/** Today's price for a report usually sold at `usual`. */
export function reportPrice(usual: number): number {
  const now = Date.now();
  return now >= STARTS_AT && now < ENDS_AT ? Math.min(PRICE, usual) : usual;
}
