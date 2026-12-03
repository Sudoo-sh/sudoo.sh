// When a failed read is tried again: a lost connection (status 0) or a server error, twice; never an answer that
// says no (4xx), which a second try would not change.
import { ApiError } from "@/api/client";

export const shouldRetry = (count: number, error: unknown) =>
  !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 2;
