import { useEffect, useState } from "react"
import { Link } from "react-router-dom"
import { ArrowLeft, BarChart3 } from "lucide-react"
import { Button } from "../components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "../components/ui/card"
import { useAppDispatch, useAppSelector } from "../store/hooks"
import { fetchInsightsAsync } from "../features/insights/insightsSlice"
import type { InsightsPeriod } from "../lib/api/client"
import type { RecoveryResult } from "../types"

const PERIODS: { value: InsightsPeriod; label: string }[] = [
  { value: "week", label: "Woche" },
  { value: "month", label: "Monat" },
  { value: "year", label: "Jahr" },
]

// Shared colour map for call outcomes — keeps the donut, legend and badges in sync.
const RESULTS: { key: RecoveryResult; label: string; color: string }[] = [
  { key: "accepted", label: "Zugesagt", color: "#10b981" },
  { key: "denied", label: "Abgelehnt", color: "#ef4444" },
  { key: "not_answered", label: "Nicht erreicht", color: "#94a3b8" },
  { key: "voicemail", label: "Mailbox", color: "#cbd5e1" },
  { key: "hung_up", label: "Aufgelegt", color: "#f59e0b" },
]

/** Donut chart for a categorical breakdown, rendered with stacked SVG arcs. */
function DonutChart({
  segments,
  total,
}: {
  segments: { label: string; value: number; color: string }[]
  total: number
}) {
  const size = 168
  const stroke = 24
  const r = (size - stroke) / 2
  const c = 2 * Math.PI * r
  let offset = 0

  return (
    <div className="relative h-44 w-44 shrink-0">
      <svg viewBox={`0 0 ${size} ${size}`} className="h-44 w-44 -rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#f3f4f6" strokeWidth={stroke} />
        {total > 0 &&
          segments
            .filter(s => s.value > 0)
            .map(s => {
              const len = (s.value / total) * c
              const dash = (
                <circle
                  key={s.label}
                  cx={size / 2}
                  cy={size / 2}
                  r={r}
                  fill="none"
                  stroke={s.color}
                  strokeWidth={stroke}
                  strokeDasharray={`${len} ${c - len}`}
                  strokeDashoffset={-offset}
                />
              )
              offset += len
              return dash
            })}
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="text-3xl font-bold tracking-tight text-gray-900">{total}</span>
        <span className="text-[11px] uppercase tracking-wider text-muted-foreground">Anrufe</span>
      </div>
    </div>
  )
}

/** Radial progress ring for a single 0..1 ratio. */
function Gauge({ value, label }: { value: number; label: string }) {
  const size = 168
  const stroke = 20
  const r = (size - stroke) / 2
  const c = 2 * Math.PI * r
  const pct = Math.max(0, Math.min(1, value))

  return (
    <div className="relative h-44 w-44 shrink-0">
      <svg viewBox={`0 0 ${size} ${size}`} className="h-44 w-44 -rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#f3f4f6" strokeWidth={stroke} />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          className="text-primary"
          stroke="currentColor"
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={`${pct * c} ${c}`}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="text-3xl font-bold tracking-tight text-primary">{Math.round(pct * 100)}%</span>
        <span className="text-[11px] uppercase tracking-wider text-muted-foreground">{label}</span>
      </div>
    </div>
  )
}

/** One horizontal bar of the recovery funnel, scaled against the funnel head. */
function FunnelBar({ label, value, max, color }: { label: string; value: number; max: number; color: string }) {
  const width = max > 0 ? Math.max((value / max) * 100, value > 0 ? 4 : 0) : 0
  return (
    <div>
      <div className="mb-1 flex items-baseline justify-between text-xs">
        <span className="font-medium text-gray-600">{label}</span>
        <span className="font-semibold text-gray-900">{value}</span>
      </div>
      <div className="h-3 w-full overflow-hidden rounded-full bg-red-50">
        <div className="h-full rounded-full transition-all" style={{ width: `${width}%`, background: color }} />
      </div>
    </div>
  )
}

// Voice-agent comparison — frontend-only, no DB model behind it. Karl-Heinz is
// the agent currently in production and uses the REAL acceptance rate from the
// data (acceptanceRate: null = take it live). Elfie is a hypothetical newer agent
// with a hardcoded, markedly higher rate. Switchable on the Zusagequote card.
const AGENTS = [
  { id: "karl-heinz", name: "Karl-Heinz", acceptanceRate: null, current: true },
  { id: "elfie", name: "Elfie", acceptanceRate: 0.52, current: false },
] as const

type AgentId = (typeof AGENTS)[number]["id"]

export default function Insights() {
  const dispatch = useAppDispatch()
  const { data: insights } = useAppSelector(state => state.insights)
  const [period, setPeriod] = useState<InsightsPeriod>("month")
  const [agentId, setAgentId] = useState<AgentId>("karl-heinz")
  const agent = AGENTS.find(a => a.id === agentId)!
  const otherAgent = AGENTS.find(a => a.id !== agentId)!
  // null rate = the live, real acceptance rate (Karl-Heinz). Never invented.
  const rateOf = (a: (typeof AGENTS)[number]) => a.acceptanceRate ?? insights?.acceptance_rate ?? 0
  const agentRate = rateOf(agent)
  const agentDeltaPp = Math.round((agentRate - rateOf(otherAgent)) * 100)

  useEffect(() => {
    dispatch(fetchInsightsAsync(period))
  }, [dispatch, period])

  const donutSegments =
    insights &&
    RESULTS.map(r => ({ label: r.label, value: insights.calls_by_result[r.key] ?? 0, color: r.color }))

  // Funnel head = all appointments; each stage narrows toward a recovered slot.
  const funnelMax = insights?.appointments_total ?? 0

  return (
    <div className="min-h-screen bg-[#fdf5f6]">
      {/* Top bar — matches the dashboard chrome. */}
      <header className="sticky top-0 z-10 border-b border-red-100 bg-white/80 backdrop-blur-sm">
        <div className="mx-auto flex max-w-[1400px] items-center justify-between px-6 py-3">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-sm shadow-primary/30">
              <BarChart3 className="h-4 w-4" />
            </div>
            <div className="leading-tight">
              <p className="text-base font-semibold tracking-tight text-gray-900">Insights</p>
              <p className="text-[11px] font-medium text-primary">powered by Fonio.ai</p>
            </div>
          </div>
          <Button asChild variant="outline" className="rounded-full border-red-200 text-primary hover:bg-red-50">
            <Link to="/dashboard">
              <ArrowLeft className="mr-2 h-4 w-4" />
              Zum Dashboard
            </Link>
          </Button>
        </div>
      </header>

      <div className="mx-auto max-w-[1400px] p-6">
        <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-gray-900">Insights</h1>
            <p className="text-sm text-muted-foreground">Praxisweite Kennzahlen der Terminrettung.</p>
          </div>
          {/* Period filter — week / month / current year. */}
          <div className="inline-flex rounded-full border border-red-200 bg-white p-0.5">
            {PERIODS.map(p => (
              <button
                key={p.value}
                type="button"
                onClick={() => setPeriod(p.value)}
                className={`rounded-full px-4 py-1.5 text-sm font-medium transition-colors ${
                  period === p.value
                    ? "bg-primary text-primary-foreground"
                    : "text-gray-600 hover:bg-red-50"
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        <Card className="rounded-2xl border border-red-100 shadow-sm shadow-red-100/40">
          <CardHeader>
            <CardTitle className="text-lg font-semibold tracking-tight">Kennzahlen</CardTitle>
          </CardHeader>
          <CardContent>
            {!insights ? (
              <p className="text-sm text-muted-foreground">Kennzahlen werden geladen…</p>
            ) : (
              <div className="grid grid-cols-2 gap-4 md:grid-cols-3 lg:grid-cols-6">
                {[
                  { label: "Termine gesamt", value: insights.appointments_total },
                  { label: "Storniert", value: insights.appointments_cancelled },
                  { label: "Recovery aktiv", value: insights.recovery_in_progress },
                  { label: "Slots gerettet", value: insights.slots_recovered },
                  { label: "Minuten gespart", value: insights.minutes_saved },
                  { label: "Zusagequote", value: `${Math.round(insights.acceptance_rate * 100)}%` },
                ].map(kpi => (
                  <div key={kpi.label} className="rounded-xl border border-red-100 bg-white p-3">
                    <p className="text-2xl font-bold tracking-tight text-primary">{kpi.value}</p>
                    <p className="text-[11px] uppercase tracking-wider text-muted-foreground">{kpi.label}</p>
                  </div>
                ))}
              </div>
            )}
            {insights && (
              <div className="mt-4 border-t border-red-100 pt-3">
                <p className="mb-2 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  Anrufe nach Ergebnis · {insights.calls_total} gesamt
                </p>
                <div className="flex flex-wrap gap-2">
                  {([
                    ["accepted", "Zugesagt", "bg-emerald-50 text-emerald-700"],
                    ["denied", "Abgelehnt", "bg-red-50 text-red-700"],
                    ["not_answered", "Nicht erreicht", "bg-gray-100 text-gray-600"],
                    ["voicemail", "Mailbox", "bg-gray-100 text-gray-600"],
                    ["hung_up", "Aufgelegt", "bg-gray-100 text-gray-600"],
                  ] as const).map(([key, label, cls]) => (
                    <span key={key} className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${cls}`}>
                      {label}
                      <span className="font-semibold">{insights.calls_by_result[key] ?? 0}</span>
                    </span>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        {/* Visual breakdown of the headline metrics. */}
        {insights && donutSegments && (
          <div className="mt-6 grid gap-6 lg:grid-cols-3">
            {/* Calls by outcome — donut + legend. */}
            <Card className="rounded-2xl border border-red-100 shadow-sm shadow-red-100/40">
              <CardHeader>
                <CardTitle className="text-base font-semibold tracking-tight">Anrufe nach Ergebnis</CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col items-center gap-4">
                <DonutChart segments={donutSegments} total={insights.calls_total} />
                <div className="grid w-full grid-cols-1 gap-1.5">
                  {donutSegments.map(s => (
                    <div key={s.label} className="flex items-center justify-between text-xs">
                      <span className="flex items-center gap-2 text-gray-600">
                        <span className="h-2.5 w-2.5 rounded-full" style={{ background: s.color }} />
                        {s.label}
                      </span>
                      <span className="font-semibold text-gray-900">
                        {s.value}
                        <span className="ml-1 font-normal text-muted-foreground">
                          {insights.calls_total > 0 ? `${Math.round((s.value / insights.calls_total) * 100)}%` : "0%"}
                        </span>
                      </span>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>

            {/* Acceptance rate per voice agent — radial gauge + agent switcher. */}
            <Card className="rounded-2xl border border-red-100 shadow-sm shadow-red-100/40">
              <CardHeader>
                <CardTitle className="text-base font-semibold tracking-tight">Zusagequote</CardTitle>
                <p className="text-[11px] text-muted-foreground">Voice-Agent Vergleich</p>
              </CardHeader>
              <CardContent className="flex flex-col items-center justify-center gap-4">
                {/* Agent switcher. */}
                <div className="inline-flex rounded-full border border-red-200 bg-white p-0.5">
                  {AGENTS.map(a => (
                    <button
                      key={a.id}
                      type="button"
                      onClick={() => setAgentId(a.id)}
                      className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                        agentId === a.id
                          ? "bg-primary text-primary-foreground"
                          : "text-gray-600 hover:bg-red-50"
                      }`}
                    >
                      {a.name}
                    </button>
                  ))}
                </div>
                <Gauge value={agentRate} label="zugesagt" />
                <div className="text-center">
                  <p className="text-xs text-muted-foreground">
                    <span className="font-semibold text-gray-900">{agent.name}</span>
                    {agent.current ? " · aktueller Agent" : " · neuer Agent"}
                  </p>
                  <p className="text-[11px] text-muted-foreground">
                    {agent.current
                      ? `${insights.calls_by_result.accepted ?? 0} von ${insights.calls_total} Anrufen zugesagt`
                      : "hochgerechnet"}
                  </p>
                  <p
                    className={`mt-0.5 text-[11px] font-medium ${
                      agentDeltaPp >= 0 ? "text-emerald-600" : "text-red-600"
                    }`}
                  >
                    {agentDeltaPp >= 0 ? "+" : ""}
                    {agentDeltaPp} Prozentpunkte ggü. {otherAgent.name}
                  </p>
                </div>
              </CardContent>
            </Card>

            {/* Recovery pipeline — funnel bars. */}
            <Card className="rounded-2xl border border-red-100 shadow-sm shadow-red-100/40">
              <CardHeader>
                <CardTitle className="text-base font-semibold tracking-tight">Rettungs-Funnel</CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col justify-center gap-3.5 py-2">
                <FunnelBar label="Termine gesamt" value={insights.appointments_total} max={funnelMax} color="#cbd5e1" />
                <FunnelBar label="Storniert" value={insights.appointments_cancelled} max={funnelMax} color="#ef4444" />
                <FunnelBar label="Slots gerettet" value={insights.slots_recovered} max={funnelMax} color="#10b981" />
                <p className="mt-2 border-t border-red-100 pt-3 text-xs text-muted-foreground">
                  <span className="text-xl font-bold tracking-tight text-primary">{insights.minutes_saved}</span>{" "}
                  Minuten Behandlungszeit zurückgewonnen
                </p>
              </CardContent>
            </Card>
          </div>
        )}
      </div>
    </div>
  )
}
