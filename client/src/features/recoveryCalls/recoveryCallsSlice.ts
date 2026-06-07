import { createSlice, createAsyncThunk } from "@reduxjs/toolkit";
import type { RecoveryCallRead } from "../../types";
import { fetchRecoveryCalls } from "../../lib/api/client";

interface RecoveryCallsState {
  items: RecoveryCallRead[];
  status: "idle" | "loading" | "succeeded" | "failed";
  error: string | null;
}

const initialState: RecoveryCallsState = {
  items: [],
  status: "idle",
  error: null,
};

export const fetchRecoveryCallsAsync = createAsyncThunk(
  "recoveryCalls/fetchRecoveryCalls",
  async () => {
    const recoveryCalls = await fetchRecoveryCalls();
    return recoveryCalls;
  }
);

const recoveryCallsSlice = createSlice({
  name: "recoveryCalls",
  initialState,
  reducers: {},
  extraReducers: (builder) => {
    builder
      .addCase(fetchRecoveryCallsAsync.pending, (state) => {
        state.status = "loading";
      })
      .addCase(fetchRecoveryCallsAsync.fulfilled, (state, action) => {
        state.status = "succeeded";
        state.items = action.payload;
      })
      .addCase(fetchRecoveryCallsAsync.rejected, (state, action) => {
        state.status = "failed";
        state.error = action.error.message || "Failed to fetch recovery calls";
      });
  },
});

export default recoveryCallsSlice.reducer;
