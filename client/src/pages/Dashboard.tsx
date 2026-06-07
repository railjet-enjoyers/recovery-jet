import { useState, useEffect, useMemo } from "react"
import { Link } from "react-router-dom"
import { Button } from "../components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "../components/ui/card"
import { User, Calendar as CalendarIcon, PhoneCall, BarChart3 } from "lucide-react"
import { Calendar } from "../components/ui/calendar"
import { Popover, PopoverContent, PopoverTrigger } from "../components/ui/popover"
import { WeekSelector } from "../components/ui/week-selector"
import { format, startOfWeek, addDays, differenceInMinutes } from "date-fns"
import { wallClock, toFloatingISO } from "../lib/time"
import { useAppDispatch, useAppSelector } from "../store/hooks"
import { fetchAppointmentsAsync, appointmentUpdated } from "../features/appointments/appointmentsSlice"
import { fetchCustomersAsync } from "../features/customers/customersSlice"
import { fetchRecoveryCallsAsync } from "../features/recoveryCalls/recoveryCallsSlice"
import { cancelAppointment, createAppointment, fetchAppointments, fetchCandidates, notifySlotTaken } from "../lib/api/client"
import type { CandidateRead, RecoveryCallRead } from "../types"

interface CalendarEvent {
  id: string
  start: Date
  end: Date
  cancelled: boolean
  recovering: boolean
  customerId: number
  appointmentId: number
}

// Calendar time grid: half-hour rows from 09:00 to 17:00. Keep all slot maths
// (timeSlots, getSlotIndex, getRowSpan, currentTimeSlot) driven off these so
// they never drift out of sync.
const GRID_START_HOUR = 9
const GRID_START_MIN = 0
const GRID_END_HOUR = 17
const GRID_END_MIN = 0
const GRID_STEP_MIN = 30

export default function Dashboard() {
  const [date, setDate] = useState<Date | undefined>(undefined)
  const [selectedDate, setSelectedDate] = useState<Date>(new Date())
  const [selectedEvent, setSelectedEvent] = useState<CalendarEvent | null>(null)
  const [actionBusy, setActionBusy] = useState(false)
  const [actionMessage, setActionMessage] = useState<string | null>(null)
  const [candidates, setCandidates] = useState<CandidateRead[]>([])
  // Double-click an empty cell to open this "create appointment" modal.
  const [newSlot, setNewSlot] = useState<{ start: Date; end: Date } | null>(null)
  const [newCustomerId, setNewCustomerId] = useState<number | "">("")
  const [createBusy, setCreateBusy] = useState(false)

  const dispatch = useAppDispatch()
  const { items: appointments, status: appointmentsStatus, error: appointmentsError } = useAppSelector(state => state.appointments)
  const { items: customers, status: customersStatus } = useAppSelector(state => state.customers)
  const { items: recoveryCalls } = useAppSelector(state => state.recoveryCalls)

  const refreshAll = () => {
    dispatch(fetchAppointmentsAsync())
    dispatch(fetchCustomersAsync())
    dispatch(fetchRecoveryCallsAsync())
  }

  const handleCancel = async (appointmentId: number) => {
    setActionBusy(true)
    setActionMessage(null)
    try {
      // Update just this slot (the response already reflects cancelled +
      // recovery-in-progress) and reload its candidate list — no full-page
      // refetch. The background poll then refreshes the rest once recovery ends.
      const updated = await cancelAppointment(appointmentId)
      dispatch(appointmentUpdated(updated))
      loadCandidates(appointmentId)
      setActionMessage("Termin storniert.")
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : "Stornieren fehlgeschlagen")
    } finally {
      setActionBusy(false)
    }
  }

  // Open the "create appointment" modal for an empty cell. Combine the column's
  // day with the row's time-of-day (both local) into a concrete 30-min slot.
  const openNewSlot = (day: Date, slot: Date) => {
    const start = new Date(
      day.getFullYear(), day.getMonth(), day.getDate(),
      slot.getHours(), slot.getMinutes(), 0
    )
    const end = new Date(start.getTime() + GRID_STEP_MIN * 60_000)
    setNewCustomerId("")
    setNewSlot({ start, end })
  }

  const handleCreateAppointment = async () => {
    if (!newSlot || newCustomerId === "") return
    setCreateBusy(true)
    try {
      await createAppointment({
        start_time: toFloatingISO(newSlot.start),
        end_time: toFloatingISO(newSlot.end),
        customer_id: newCustomerId,
      })
      setActionMessage("Termin erstellt.")
      setNewSlot(null)
      refreshAll()
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : "Erstellen fehlgeschlagen")
    } finally {
      setCreateBusy(false)
    }
  }

  const loadCandidates = async (appointmentId: number) => {
    try {
      setCandidates(await fetchCandidates(appointmentId))
    } catch {
      setCandidates([])
    }
  }

  const handleSlotTaken = async (customerId: number) => {
    setActionBusy(true)
    setActionMessage(null)
    try {
      const res = await notifySlotTaken(customerId)
      const who = res.customer?.customer_name ?? "Patient"
      setActionMessage(`Rückruf "schon vergeben" an ${who} gestartet.`)
      refreshAll()
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : "Rückruf fehlgeschlagen")
    } finally {
      setActionBusy(false)
    }
  }

  useEffect(() => {
    refreshAll()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dispatch])

  // Load the ranked candidate roster whenever a slot is selected, and refresh it
  // alongside the live poll so per-person "already called" state stays current.
  useEffect(() => {
    if (selectedEvent) loadCandidates(selectedEvent.appointmentId)
    else setCandidates([])
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedEvent, recoveryCalls])

  // Keep the focused appointment focused across refreshes: re-derive the selected
  // event from the freshly fetched appointments (matched by id) instead of holding
  // the snapshot taken at click time. Without this, cancelling (which refetches)
  // would show stale data or let a slot collision shift the focus to another slot.
  useEffect(() => {
    setSelectedEvent(prev => {
      if (!prev) return prev
      const appt = appointments.find(a => a.id === prev.appointmentId)
      if (!appt) return prev
      return {
        id: `appt-${appt.id}`,
        start: wallClock(appt.start_time),
        end: wallClock(appt.end_time),
        cancelled: appt.cancelled,
        recovering: appt.recovering,
        customerId: appt.customer_id,
        appointmentId: appt.id,
      }
    })
  }, [appointments])

  useEffect(() => {
    if (appointments.length > 0 && !date) {
      const firstApptDate = wallClock(appointments[0].start_time)
      setSelectedDate(firstApptDate)
      setDate(firstApptDate)
    }
  }, [appointments, date])

  const anyRecovering = useMemo(
    () => appointments.some(a => a.recovering),
    [appointments]
  )

  // While a slot is recovering, poll *in the background* (a plain fetch that does
  // not touch the store, so nothing re-renders). Only when recovery has finished
  // — no slot is recovering anymore — do we refresh the UI once.
  useEffect(() => {
    if (!anyRecovering) return
    const interval = setInterval(async () => {
      try {
        const fresh = await fetchAppointments()
        if (!fresh.some(a => a.recovering)) {
          dispatch(fetchAppointmentsAsync())
          dispatch(fetchRecoveryCallsAsync())
        }
      } catch {
        // Transient fetch error — keep polling, refresh on a later tick.
      }
    }, 4000)
    return () => clearInterval(interval)
  }, [anyRecovering, dispatch])

  const getCustomerName = (customerId: number) => customers.find(c => c.id === customerId)?.name ?? "Unbekannt"

  // Latest recovery call per appointment, used for recovered status + summary.
  const latestCallByAppointment = useMemo(() => {
    const map: Record<number, RecoveryCallRead> = {}
    recoveryCalls.forEach(call => {
      const existing = map[call.appointment_id]
      if (!existing || call.start_time > existing.start_time) {
        map[call.appointment_id] = call
      }
    })
    return map
  }, [recoveryCalls])

  const timeSlots = useMemo(() => {
    const slots = []
    // Build the grid in local time so labels (rendered by date-fns `format`,
    // which is local) read 09:00–17:00 instead of being shifted by the
    // browser's UTC offset.
    const start = new Date(
      selectedDate.getFullYear(), selectedDate.getMonth(), selectedDate.getDate(),
      GRID_START_HOUR, GRID_START_MIN, 0
    )
    const end = new Date(
      selectedDate.getFullYear(), selectedDate.getMonth(), selectedDate.getDate(),
      GRID_END_HOUR, GRID_END_MIN, 0
    )
    for (let t = new Date(start); t <= end; t.setMinutes(t.getMinutes() + GRID_STEP_MIN)) {
      slots.push(new Date(t))
    }
    return slots
  }, [selectedDate])

  const weekDays = useMemo(() => {
    const start = startOfWeek(selectedDate, { weekStartsOn: 1 })
    return Array.from({ length: 5 }, (_, i) => addDays(start, i))
  }, [selectedDate])

  const getSlotIndex = (time: Date) => {
    // Index = how many grid steps past 09:00 *that event's own day*, in local
    // time. Basing it on the event's day (not selectedDate) keeps it a pure
    // time-of-day index that works for every column in the week.
    const base = new Date(
      time.getFullYear(), time.getMonth(), time.getDate(),
      GRID_START_HOUR, GRID_START_MIN, 0
    )
    return Math.max(0, Math.floor(differenceInMinutes(time, base) / GRID_STEP_MIN))
  }

  const getRowSpan = (event: CalendarEvent) => Math.max(1, Math.ceil(differenceInMinutes(event.end, event.start) / GRID_STEP_MIN))

  // Only an actively-recovering slot stands out (amber + pulsing dot); a
  // cancelled slot reads muted/grey; everything else is a neutral booked slot.
  const getStatusBg = (e: CalendarEvent) => {
    if (e.recovering) return "#fffbeb" // amber-50
    if (e.cancelled) return "#f4f4f5"
    return "#ffe4e6" // soft ÖBB red fill
  }

  const getStatusText = (e: CalendarEvent) => {
    if (e.recovering) return "text-amber-700"
    if (e.cancelled) return "text-gray-400"
    return "text-gray-700"
  }

  const getStatusIndicator = (e: CalendarEvent) => {
    if (e.recovering) return (
      <span className="absolute top-1 right-1 flex h-2 w-2">
        <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-amber-500 opacity-75" />
        <span className="relative inline-flex rounded-full h-2 w-2 bg-amber-500" />
      </span>
    )
    if (e.cancelled) return <div className="absolute top-1 right-1 w-2 h-2 bg-gray-300 rounded-full" />
    return null
  }

  // Build events grouped by day and start slot
  const eventsByDayAndSlot: Record<number, Record<number, CalendarEvent>> = useMemo(() => {
    const map: Record<number, Record<number, CalendarEvent>> = {}
    appointments.forEach(appt => {
      const event: CalendarEvent = {
        id: `appt-${appt.id}`,
        start: wallClock(appt.start_time),
        end: wallClock(appt.end_time),
        cancelled: appt.cancelled,
        recovering: appt.recovering,
        customerId: appt.customer_id,
        appointmentId: appt.id,
      }
      const dayIdx = weekDays.findIndex(d =>
        d.getFullYear() === event.start.getFullYear() &&
        d.getMonth() === event.start.getMonth() &&
        d.getDate() === event.start.getDate()
      )
      if (dayIdx === -1) return
      const slotIdx = getSlotIndex(event.start)
      if (slotIdx < 0 || slotIdx >= timeSlots.length) return
      if (!map[dayIdx]) map[dayIdx] = {}
      map[dayIdx][slotIdx] = event
    })
    return map
  }, [appointments, weekDays, timeSlots, getSlotIndex])

  const currentTimeSlot = useMemo(() => {
    const now = new Date()
    const totalMinutes = now.getHours() * 60 + now.getMinutes()
    const gridStart = GRID_START_HOUR * 60 + GRID_START_MIN
    const gridEnd = GRID_END_HOUR * 60 + GRID_END_MIN
    if (totalMinutes < gridStart || totalMinutes >= gridEnd) return -1
    return Math.floor((totalMinutes - gridStart) / GRID_STEP_MIN)
  }, [])

  const isLoading = appointmentsStatus === "loading" || customersStatus === "loading"
  const hasError = appointmentsStatus === "failed"

  if (isLoading) return <div className="min-h-screen bg-[#fdf5f6] p-6"><p className="text-muted-foreground">Loading...</p></div>
  if (hasError) return <div className="min-h-screen bg-[#fdf5f6] p-6"><p className="text-destructive">Error: {appointmentsError}</p></div>

  return (
    <div className="min-h-screen bg-[#fdf5f6]">
      {/* Top bar — ÖBB-style: white surface, red brand mark, generous spacing */}
      <header className="sticky top-0 z-10 border-b border-red-100 bg-white/80 backdrop-blur-sm">
        <div className="mx-auto flex max-w-[1400px] items-center justify-between px-6 py-3">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-sm shadow-primary/30">
              <PhoneCall className="h-4 w-4" />
            </div>
            <div className="leading-tight">
              <p className="text-base font-semibold tracking-tight text-gray-900">RecoveryJet</p>
              <p className="text-[11px] font-medium text-primary">powered by Fonio.ai</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Button asChild variant="outline" className="rounded-full border-red-200 text-primary hover:bg-red-50">
              <Link to="/insights">
                <BarChart3 className="mr-2 h-4 w-4" />
                Insights
              </Link>
            </Button>
            <Button variant="outline" size="icon" className="rounded-full border-red-200 text-primary hover:bg-red-50" onClick={() => {}}>
              <User className="h-4 w-4" />
            </Button>
          </div>
        </div>
      </header>

      <div className="mx-auto max-w-[1400px] p-6">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-gray-900">Recovery Dashboard</h1>
          <p className="text-sm text-muted-foreground">Appointment cancelled? Get back on track using RecoveryJet.</p>
        </div>
        <div className="flex items-center gap-2">
          <WeekSelector date={selectedDate} onChange={setSelectedDate} />
          <Popover>
            <PopoverTrigger asChild>
              <Button variant="outline" className="w-[200px] justify-start text-left font-normal h-9 border-red-200">
                <CalendarIcon className="mr-2 h-4 w-4 text-primary" />
                {date ? format(date, "PPP") : "Pick a date"}
              </Button>
            </PopoverTrigger>
            <PopoverContent className="w-auto p-0">
              <Calendar mode="single" selected={date} onSelect={d => { if (d) { setSelectedDate(d); setDate(d) } }} />
            </PopoverContent>
          </Popover>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
        <div className="lg:col-span-3">
          <Card className="rounded-2xl border border-red-100 shadow-sm shadow-red-100/40 py-0">
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <div className="min-w-[800px]">
                  {/* Header */}
                  <div className="grid grid-cols-6 border-b border-red-100">
                    <div className="text-right pr-4 py-3 text-xs font-medium text-gray-500 bg-red-50/40 border-r border-red-100"></div>
                    {weekDays.map(day => (
                      <div key={day.toString()} className="text-center py-3 border-r border-red-100 bg-red-50/40">
                        <div className="text-xs font-semibold text-gray-700">{format(day, "EEE")}</div>
                        <div className="text-[10px] text-muted-foreground">{format(day, "MMM do")}</div>
                      </div>
                    ))}
                  </div>

                  {/* Time rows */}
                  {timeSlots.map((slot, slotIdx) => (
                    <div key={slotIdx} className="grid grid-cols-6 min-h-[56px]">
                      {/* Time label column */}
                      <div className={`text-right pr-4 py-2 text-xs text-muted-foreground bg-red-50/40 border-b border-r border-red-100 ${slotIdx === timeSlots.length - 1 ? 'border-b-0' : ''} ${currentTimeSlot === slotIdx ? 'relative' : ''}`}>
                        {format(slot, "HH:mm")}
                        {currentTimeSlot === slotIdx && <div className="absolute left-0 top-0 bottom-0 w-0.5 bg-primary" />}
                      </div>

                      {/* Day columns */}
                      {weekDays.map((_, dayIdx) => {
                        const event = eventsByDayAndSlot[dayIdx]?.[slotIdx]
                        if (!event) {
                          return (
                            <div
                              key={dayIdx}
                              className={`border-b border-r border-red-50 bg-white hover:bg-red-50/60 cursor-pointer ${slotIdx === timeSlots.length - 1 ? 'border-b-0' : ''}`}
                              title="Doppelklick: Termin erstellen"
                              onDoubleClick={() => openNewSlot(weekDays[dayIdx], timeSlots[slotIdx])}
                            />
                          )
                        }

                        const rowSpan = getRowSpan(event)
                        const isFirstRow = slotIdx === getSlotIndex(event.start)

                        // Only render on first row to avoid duplicates
                        if (!isFirstRow) {
                          return (
                            <div key={dayIdx} className={`border-b border-r border-red-50 bg-white ${slotIdx === timeSlots.length - 1 ? 'border-b-0' : ''}`} />
                          )
                        }

                        return (
                          <div key={dayIdx} className={`border-b border-r border-red-50 bg-white ${slotIdx === timeSlots.length - 1 ? 'border-b-0' : ''} relative`}>
                            <div
                              className="absolute inset-x-0 text-xs cursor-pointer hover:shadow-md hover:-translate-y-px hover:saturate-200 transition-all"
                              style={{
                                backgroundColor: getStatusBg(event),
                                color: getStatusText(event),
                                height: `calc(${rowSpan} * 100% + ${rowSpan - 1}px)`,
                                top: 0
                              }}
                              onClick={() => setSelectedEvent(event)}
                            >
                              {getStatusIndicator(event)}
                              <div className="p-1">
                                <div className="font-medium truncate">{getCustomerName(event.customerId)}</div>
                                <div className="text-[10px] opacity-70">
                                  {format(event.start, "HH:mm")} – {format(event.end, "HH:mm")}
                                </div>
                              </div>
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  ))}
                </div>
              </div>
            </CardContent>
          </Card>
        </div>

        {/* Details panel */}
        <div className="lg:col-span-1">
          <Card className="rounded-2xl border border-red-100 shadow-sm shadow-red-100/40">
            <CardHeader>
              <CardTitle className="text-lg font-semibold tracking-tight">Termin-Details</CardTitle>
            </CardHeader>
            <CardContent>
              {selectedEvent ? (
                <div className="space-y-4">
                  <div className="flex items-center justify-between">
                    <h3 className="font-semibold text-gray-900">{getCustomerName(selectedEvent.customerId)}</h3>
                    <span className={`inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium rounded-full ${
                      selectedEvent.recovering ? "bg-amber-50 text-amber-700" :
                      selectedEvent.cancelled ? "bg-gray-100 text-gray-500" :
                      "bg-red-50 text-red-700"
                    }`}>
                      {selectedEvent.recovering ? "Recovery läuft" :
                       selectedEvent.cancelled ? "Storniert" : "Termin"}
                    </span>
                  </div>
                  <div className="pt-3 border-t border-red-100 space-y-3 text-sm">
                    <div>
                      <p className="text-muted-foreground text-xs uppercase tracking-wider">Patient</p>
                      <p className="text-gray-900">{getCustomerName(selectedEvent.customerId)}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground text-xs uppercase tracking-wider">Datum</p>
                      <p className="text-gray-900">{format(selectedEvent.start, "EEE, d. MMM yyyy")}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground text-xs uppercase tracking-wider">Zeit</p>
                      <p className="text-gray-900">{format(selectedEvent.start, "HH:mm")} – {format(selectedEvent.end, "HH:mm")}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground text-xs uppercase tracking-wider">Dauer</p>
                      <p className="text-gray-900">{Math.round((selectedEvent.end.getTime() - selectedEvent.start.getTime()) / 60000)} min</p>
                    </div>
                  </div>

                  {(() => {
                    const call = latestCallByAppointment[selectedEvent.appointmentId]
                    if (!call) return null
                    return (
                      <div className="pt-3 border-t border-red-100 space-y-2 text-sm">
                        <div className="flex items-center justify-between">
                          <p className="text-muted-foreground text-xs uppercase tracking-wider">Letzter Anruf</p>
                          <span className="rounded-full bg-red-50 px-2 py-0.5 text-[11px] font-medium text-red-700">{call.result}</span>
                        </div>
                        {call.summary && (
                          <p className="rounded-lg bg-red-50/60 p-2.5 text-gray-700 whitespace-pre-wrap">{call.summary}</p>
                        )}
                      </div>
                    )
                  })()}

                  <div className="pt-3 border-t border-red-100 space-y-2">
                    {!selectedEvent.cancelled && (
                      <Button
                        variant="outline"
                        className="w-full border-red-200 text-gray-700 hover:bg-red-50"
                        disabled={actionBusy}
                        onClick={() => handleCancel(selectedEvent.appointmentId)}
                      >
                        Termin stornieren
                      </Button>
                    )}
                    {selectedEvent.recovering && (
                      <p className="rounded-lg bg-amber-50 px-2.5 py-2 text-xs font-medium text-amber-700">
                        Recovery läuft… Kandidaten werden automatisch angerufen.
                      </p>
                    )}
                    {actionMessage && (
                      <p className="rounded-lg bg-red-50/60 px-2.5 py-2 text-xs text-red-800">{actionMessage}</p>
                    )}
                  </div>

                  {/* Ranked waitlist for this slot — the demo roster, best first.
                      Recovery dials these automatically on cancellation; already-
                      contacted people are tagged so you can watch it walk the list. */}
                  <div className="pt-2 border-t border-gray-100 space-y-2">
                    <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                      Warteliste · KI-Ranking
                    </p>
                    {candidates.length === 0 ? (
                      <p className="text-xs text-muted-foreground">
                        Keine Kandidaten für diesen Slot.
                      </p>
                    ) : (
                      <ol className="space-y-1.5">
                        {candidates.map((c, idx) => {
                          const contacted = recoveryCalls.some(
                            call =>
                              call.appointment_id === selectedEvent.appointmentId &&
                              call.customer_id === c.customer_id
                          )
                          return (
                            <li
                              key={c.customer_id}
                              className={`flex items-center justify-between gap-2 rounded-xl border px-2.5 py-2 transition-colors ${
                                contacted
                                  ? "border-red-100 bg-red-50/30 opacity-70"
                                  : "border-red-100 bg-white hover:border-red-300 hover:bg-red-50/40"
                              }`}
                            >
                              <div className="flex min-w-0 items-center gap-2.5">
                                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-[11px] font-semibold text-primary">
                                  {idx + 1}
                                </span>
                                <div className="min-w-0">
                                  <p className="truncate text-sm font-medium text-gray-900">
                                    {c.customer_name}
                                    {contacted && (
                                      <span className="ml-1.5 text-[10px] font-normal text-muted-foreground">
                                        kontaktiert
                                      </span>
                                    )}
                                  </p>
                                  <p className="truncate text-[10px] text-muted-foreground">
                                    Score {c.score.toFixed(2)} · {c.explanation}
                                  </p>
                                </div>
                              </div>
                            </li>
                          )
                        })}
                      </ol>
                    )}
                    {candidates.length > 0 && (
                      <Button
                        variant="ghost"
                        className="w-full text-xs text-muted-foreground hover:text-primary"
                        disabled={actionBusy}
                        onClick={() =>
                          handleSlotTaken(candidates[0].customer_id)
                        }
                      >
                        Erstem Kandidaten „schon vergeben" mitteilen
                      </Button>
                    )}
                  </div>
                </div>
              ) : (
                <p className="text-sm text-muted-foreground">{appointments.length} Termine geladen. Wähle einen Termin im Kalender.</p>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
      </div>

      {/* Create-appointment modal — opened by double-clicking an empty cell. */}
      {newSlot && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          onClick={() => setNewSlot(null)}
        >
          <div
            className="w-full max-w-sm rounded-2xl border border-red-100 bg-white p-5 shadow-lg"
            onClick={e => e.stopPropagation()}
          >
            <h2 className="text-lg font-semibold tracking-tight text-gray-900">Termin erstellen</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              {format(newSlot.start, "EEE, d. MMM yyyy")} · {format(newSlot.start, "HH:mm")} – {format(newSlot.end, "HH:mm")}
            </p>
            <label className="mt-4 block text-xs font-medium uppercase tracking-wider text-muted-foreground">
              Patient:in
            </label>
            <select
              className="mt-1 w-full rounded-lg border border-red-200 bg-white px-3 py-2 text-sm"
              value={newCustomerId}
              onChange={e => setNewCustomerId(e.target.value === "" ? "" : Number(e.target.value))}
            >
              <option value="">— auswählen —</option>
              {[...customers].sort((a, b) => a.name.localeCompare(b.name)).map(c => (
                <option key={c.id} value={c.id}>{c.name}</option>
              ))}
            </select>
            <div className="mt-5 flex justify-end gap-2">
              <Button variant="outline" className="border-red-200" onClick={() => setNewSlot(null)}>
                Abbrechen
              </Button>
              <Button disabled={newCustomerId === "" || createBusy} onClick={handleCreateAppointment}>
                {createBusy ? "Erstellen…" : "Termin erstellen"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
