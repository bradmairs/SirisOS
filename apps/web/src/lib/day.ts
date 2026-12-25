/** A day as YYYY-MM-DD by this device's clock. `toISOString()` gives the UTC day, which in Melbourne is still yesterday
    until 10 or 11 in the morning. */
export const dayOf = (d: Date) => d.toLocaleDateString("en-CA");
export const today = () => dayOf(new Date());
export const daysAgo = (n: number) => { const d = new Date(); d.setDate(d.getDate() - n); return dayOf(d); };
