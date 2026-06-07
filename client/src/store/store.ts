import { configureStore } from "@reduxjs/toolkit";
import appointmentsReducer from "../features/appointments/appointmentsSlice";
import customersReducer from "../features/customers/customersSlice";
import recoveryCallsReducer from "../features/recoveryCalls/recoveryCallsSlice";
import insightsReducer from "../features/insights/insightsSlice";

export const store = configureStore({
  reducer: {
    appointments: appointmentsReducer,
    customers: customersReducer,
    recoveryCalls: recoveryCallsReducer,
    insights: insightsReducer,
  },
});

export type RootState = ReturnType<typeof store.getState>;
export type AppDispatch = typeof store.dispatch;
