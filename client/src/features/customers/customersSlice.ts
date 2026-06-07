import { createSlice, createAsyncThunk } from "@reduxjs/toolkit";
import type { CustomerRead } from "../../types";
import { fetchCustomers } from "../../lib/api/client";

interface CustomersState {
  items: CustomerRead[];
  status: "idle" | "loading" | "succeeded" | "failed";
  error: string | null;
}

const initialState: CustomersState = {
  items: [],
  status: "idle",
  error: null,
};

export const fetchCustomersAsync = createAsyncThunk(
  "customers/fetchCustomers",
  async () => {
    const customers = await fetchCustomers();
    return customers;
  }
);

const customersSlice = createSlice({
  name: "customers",
  initialState,
  reducers: {},
  extraReducers: (builder) => {
    builder
      .addCase(fetchCustomersAsync.pending, (state) => {
        state.status = "loading";
      })
      .addCase(fetchCustomersAsync.fulfilled, (state, action) => {
        state.status = "succeeded";
        state.items = action.payload;
      })
      .addCase(fetchCustomersAsync.rejected, (state, action) => {
        state.status = "failed";
        state.error = action.error.message || "Failed to fetch customers";
      });
  },
});

export default customersSlice.reducer;
