// Appointment times are *floating* wall-clock values: the backend stores and
// echoes the literal clock time the voice agent reads to the patient, and its
// serialized ISO string carries those exact digits (e.g. "...T08:30:00+00:00").
// So the UI must render the literal H:M from the string and NEVER apply a
// timezone conversion — doing so drifts the display away from what the caller
// actually hears (the bug where Termin-Details showed 10:30 for an 08:30 call).

const ISO_RE = /(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?/

/**
 * Parse the literal Y-M-D H:M(:S) out of an ISO string into a local Date holding
 * those exact fields, ignoring any trailing `Z` / `+hh:mm` offset. The resulting
 * Date renders (via date-fns `format`) and slots into the grid as the same clock
 * time on any machine, matching the backend / caller.
 */
export function wallClock(iso: string): Date {
  const m = ISO_RE.exec(iso)
  if (!m) return new Date(iso)
  const [, y, mo, d, h, mi, s] = m
  return new Date(+y, +mo - 1, +d, +h, +mi, s ? +s : 0)
}

const p2 = (n: number) => String(n).padStart(2, "0")

/**
 * Serialize a local Date's wall-clock fields as a floating ISO string (no zone),
 * so the backend stores exactly the digits the user picked on the calendar grid.
 */
export function toFloatingISO(d: Date): string {
  return (
    `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}` +
    `T${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`
  )
}
