import { createSlice, createAsyncThunk } from "@reduxjs/toolkit";
import type { InsightsRead } from "../../types";
import { fetchInsights, type InsightsPeriod } from "../../lib/api/client";

interface InsightsState {
  data: InsightsRead | null;
  status: "idle" | "loading" | "succeeded" | "failed";
  error: string | null;
}

const initialState: InsightsState = {
  data: null,
  status: "idle",
  error: null,
};

export const fetchInsightsAsync = createAsyncThunk<InsightsRead, InsightsPeriod>(
  "insights/fetchInsights",
  async (period) => {
    return await fetchInsights(period);
  }
);

const insightsSlice = createSlice({
  name: "insights",
  initialState,
  reducers: {},
  extraReducers: (builder) => {
    builder
      .addCase(fetchInsightsAsync.pending, (state) => {
        state.status = "loading";
      })
      .addCase(fetchInsightsAsync.fulfilled, (state, action) => {
        state.status = "succeeded";
        state.data = action.payload;
      })
      .addCase(fetchInsightsAsync.rejected, (state, action) => {
        state.status = "failed";
        state.error = action.error.message || "Failed to fetch insights";
      });
  },
});

export default insightsSlice.reducer;
