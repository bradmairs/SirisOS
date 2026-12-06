/**
 * Switches for things that are kept but not shown.
 *
 * 12.24: Apple Health now comes from the SirisOS iPhone app (`POST /api/v1/health/import/app`). Health Auto Export's
 * setup (its address, key, setup check and steps) is hidden, not deleted: the route, the key and every screen are still
 * here, and an export that's still running keeps working. Set this to true to show it again.
 */
export const SHOW_HEALTH_AUTO_EXPORT = false;

/** What sends Apple Health, in the words a screen uses. */
export const HEALTH_SENDER = SHOW_HEALTH_AUTO_EXPORT ? "Health Auto Export" : "the SirisOS iPhone app";
