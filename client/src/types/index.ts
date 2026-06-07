export interface AppointmentRead {
  id: number;
  start_time: string;
  end_time: string;
  earliest_possible_date: string | null;
  cancelled: boolean;
  recovering: boolean;
  customer_id: number;
  created_at: string;
  updated_at: string;
}

export interface CustomerRead {
  id: number;
  name: string;
  salutation: string | null;
  birthdate: string | null;
  flexibility: number;
  agent_learnings: string | null;
  phone_number: string | null;
  client_id: number;
  created_at: string;
  updated_at: string;
}

export type RecoveryResult = "not_answered" | "hung_up" | "accepted" | "denied" | "voicemail";
export type CallDirection = "incoming" | "outgoing";

export interface RecoveryCallRead {
  id: number;
  result: RecoveryResult;
  direction: CallDirection;
  start_time: string;
  end_time: string | null;
  transcript: string | null;
  summary: string | null;
  appointment_id: number;
  customer_id: number;
  created_at: string;
  updated_at: string;
}

export interface CandidateRead {
  customer_id: number;
  customer_name: string;
  current_appointment_id: number;
  score: number;
  used_model: boolean;
  explanation: string;
  contributions: Record<string, number>;
  features: Record<string, number>;
}

export interface InsightsRead {
  appointments_total: number;
  appointments_cancelled: number;
  recovery_in_progress: number;
  slots_recovered: number;
  minutes_saved: number;
  calls_total: number;
  calls_by_result: Record<RecoveryResult, number>;
  acceptance_rate: number;
  generated_at: string;
}

export interface RecoverResponse {
  status: string;
  appointment_id?: number;
  to_number?: string;
  agent_id?: string;
  candidate?: {
    customer_id: number;
    customer_name: string;
    score: number;
    explanation: string;
  };
  customer?: {
    customer_id: number;
    customer_name: string;
  };
  request?: unknown;
  fonio_response?: unknown;
}
