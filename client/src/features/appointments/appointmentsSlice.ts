import { createSlice, createAsyncThunk, type PayloadAction } from "@reduxjs/toolkit";
import type { AppointmentRead } from "../../types";
import { fetchAppointments } from "../../lib/api/client";

interface AppointmentsState {
  items: AppointmentRead[];
  status: "idle" | "loading" | "succeeded" | "failed";
  error: string | null;
}

const initialState: AppointmentsState = {
  items: [],
  status: "idle",
  error: null,
};

export const fetchAppointmentsAsync = createAsyncThunk(
  "appointments/fetchAppointments",
  async () => {
    const appointments = await fetchAppointments();
    return appointments;
  }
);

const appointmentsSlice = createSlice({
  name: "appointments",
  initialState,
  reducers: {
    // Upsert a single appointment in place (e.g. after a cancel) so the UI can
    // reflect one slot's change without refetching the whole list.
    appointmentUpdated(state, action: PayloadAction<AppointmentRead>) {
      const idx = state.items.findIndex((a) => a.id === action.payload.id);
      if (idx >= 0) state.items[idx] = action.payload;
      else state.items.push(action.payload);
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(fetchAppointmentsAsync.pending, (state) => {
        state.status = "loading";
      })
      .addCase(fetchAppointmentsAsync.fulfilled, (state, action) => {
        state.status = "succeeded";
        state.items = action.payload;
      })
      .addCase(fetchAppointmentsAsync.rejected, (state, action) => {
        state.status = "failed";
        state.error = action.error.message || "Failed to fetch appointments";
      });
  },
});

export const { appointmentUpdated } = appointmentsSlice.actions;
export default appointmentsSlice.reducer;
