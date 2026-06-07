import type {
  AppointmentRead,
  CandidateRead,
  CustomerRead,
  InsightsRead,
  RecoverResponse,
  RecoveryCallRead,
} from "../../types";

const API_BASE_URL = "/api";

export const fetchAppointments = async (): Promise<AppointmentRead[]> => {
  const response = await fetch(`${API_BASE_URL}/appointments`);
  if (!response.ok) {
    throw new Error("Failed to fetch appointments");
  }
  return response.json();
};

export const fetchCustomers = async (): Promise<CustomerRead[]> => {
  const response = await fetch(`${API_BASE_URL}/customers`);
  if (!response.ok) {
    throw new Error("Failed to fetch customers");
  }
  return response.json();
};

export const fetchRecoveryCalls = async (): Promise<RecoveryCallRead[]> => {
  const response = await fetch(`${API_BASE_URL}/recovery-calls`);
  if (!response.ok) {
    return [];
  }
  return response.json();
};

export type InsightsPeriod = "week" | "month" | "year";

export const fetchInsights = async (
  period: InsightsPeriod = "month"
): Promise<InsightsRead> => {
  const response = await fetch(`${API_BASE_URL}/insights?period=${period}`);
  if (!response.ok) {
    throw new Error("Failed to fetch insights");
  }
  return response.json();
};

export interface AppointmentCreate {
  start_time: string;
  end_time: string;
  customer_id: number;
  earliest_possible_date?: string;
}

export const createAppointment = async (
  payload: AppointmentCreate
): Promise<AppointmentRead> => {
  const response = await fetch(`${API_BASE_URL}/appointments`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.detail || "Failed to create appointment");
  }
  return response.json();
};

export const cancelAppointment = async (
  appointmentId: number
): Promise<AppointmentRead> => {
  const response = await fetch(`${API_BASE_URL}/appointments/${appointmentId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ cancelled: true }),
  });
  if (!response.ok) {
    throw new Error("Failed to cancel appointment");
  }
  return response.json();
};

export const fetchCandidates = async (
  appointmentId: number
): Promise<CandidateRead[]> => {
  const response = await fetch(
    `${API_BASE_URL}/appointments/${appointmentId}/candidates`
  );
  if (!response.ok) {
    throw new Error("Failed to fetch candidates");
  }
  return response.json();
};

export const startRecovery = async (
  appointmentId: number,
  dryRun = false,
  customerId?: number
): Promise<RecoverResponse> => {
  const params = new URLSearchParams({ dry_run: String(dryRun) });
  if (customerId != null) params.set("customer_id", String(customerId));
  const response = await fetch(
    `${API_BASE_URL}/fonio/recover/${appointmentId}?${params.toString()}`,
    { method: "POST" }
  );
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.detail || "Failed to start recovery call");
  }
  return response.json();
};

export const notifySlotTaken = async (
  customerId: number,
  dryRun = false
): Promise<RecoverResponse> => {
  const response = await fetch(
    `${API_BASE_URL}/fonio/slot-taken/${customerId}?dry_run=${dryRun}`,
    { method: "POST" }
  );
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.detail || "Failed to place call-back");
  }
  return response.json();
};
