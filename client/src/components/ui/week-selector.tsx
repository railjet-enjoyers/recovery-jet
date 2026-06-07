import { format, addWeeks, subWeeks, startOfWeek, endOfWeek } from "date-fns"
import { cn } from "../../lib/utils"
import { Button } from "./button"
import { ChevronLeft, ChevronRight } from "lucide-react"

export interface WeekSelectorProps {
  date: Date
  onChange: (date: Date) => void
  className?: string
  showWeekRange?: boolean
}

export function WeekSelector({
  date,
  onChange,
  className,
  showWeekRange = true,
}: WeekSelectorProps) {
  const goToPreviousWeek = () => onChange(subWeeks(date, 1))
  const goToNextWeek = () => onChange(addWeeks(date, 1))
  const goToToday = () => onChange(new Date())

  const weekStart = startOfWeek(date, { weekStartsOn: 1 })
  const weekEnd = endOfWeek(date, { weekStartsOn: 1 })

  return (
    <div className={cn("flex items-center gap-1", className)}>
      <Button
        variant="outline"
        size="sm"
        className="h-7 w-7 p-0"
        onClick={goToPreviousWeek}
        aria-label="Go to previous week"
      >
        <ChevronLeft className="h-4 w-4" />
      </Button>
      
      <Button
        variant="outline"
        size="sm"
        className="h-7 px-2 text-xs"
        onClick={goToToday}
      >
        Today
      </Button>
      
      <Button
        variant="outline"
        size="sm"
        className="h-7 w-7 p-0"
        onClick={goToNextWeek}
        aria-label="Go to next week"
      >
        <ChevronRight className="h-4 w-4" />
      </Button>
      
      {showWeekRange && (
        <span className="text-sm font-medium text-muted-foreground ml-2 hidden sm:inline">
          {format(weekStart, "MMM dd")} - {format(weekEnd, "MMM dd, yyyy")}
        </span>
      )}
    </div>
  )
}