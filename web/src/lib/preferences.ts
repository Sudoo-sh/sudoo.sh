// Personal preferences, kept on the server for the account (GET/PUT/DELETE /api/v1/account/preferences), so a view,
// a filter or a favourite follows the person to every browser. usePreference reads one key from the shared query and
// changes it at once on the screen (optimistic), then on the server; a refusal puts the old value back.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { api } from "@/api/client";

export type Preferences = Record<string, unknown>;

export const PREFERENCES_KEY = ["preferences"] as const;

/** The saved preferences (only the keys changed from the default). */
export function usePreferences(enabled = true) {
  return useQuery({
    queryKey: PREFERENCES_KEY,
    queryFn: () => api.get<Preferences>("/account/preferences"),
    staleTime: Infinity,
    retry: 1,
    enabled,
  });
}

/** Sends `changes` (null: back to the default) and keeps the screen in step: at once, then with the server's answer,
 *  or back to what it was when the server refuses. */
export function useSavePreferences() {
  const client = useQueryClient();
  const mutation = useMutation({
    mutationKey: PREFERENCES_KEY,
    mutationFn: (changes: Preferences) => api.put<Preferences>("/account/preferences", changes),
    onMutate: async (changes: Preferences) => {
      await client.cancelQueries({ queryKey: PREFERENCES_KEY });
      const before = client.getQueryData<Preferences>(PREFERENCES_KEY);
      client.setQueryData<Preferences>(PREFERENCES_KEY, (old) => applyChanges(old ?? {}, changes));
      return { before };
    },
    onError: (_error, _changes, context) => {
      if (context?.before !== undefined) client.setQueryData(PREFERENCES_KEY, context.before);
    },
    // a later change still on its way keeps its value on the screen: only the last answer is written
    onSuccess: (saved) => {
      if (client.isMutating({ mutationKey: PREFERENCES_KEY }) <= 1) client.setQueryData(PREFERENCES_KEY, saved);
    },
  });
  return mutation.mutate;
}

/** The preferences with `changes` applied: a value set, null removed. */
export function applyChanges(current: Preferences, changes: Preferences): Preferences {
  const next = { ...current };
  for (const [key, value] of Object.entries(changes)) {
    if (value === null || value === undefined) delete next[key];
    else next[key] = value;
  }
  return next;
}

/** One preference: its saved value when `valid` accepts it, else `start`; and a setter (setting `start` removes it,
 *  so the default may change later for those who never chose). Until the preferences arrive, `start` is used. */
export function usePreference<T>(key: string, start: T, valid?: (value: unknown) => value is T) {
  const { data } = usePreferences();
  const save = useSavePreferences();
  const raw = data?.[key];
  const value = raw !== undefined && (valid ? valid(raw) : true) ? (raw as T) : start;
  const set = useCallback(
    (next: T) => save({ [key]: sameValue(next, start) ? null : (next as unknown) }),
    [key, save, start],
  );
  return [value, set] as const;
}

/** Whether the preferences have arrived (a page that moves on a saved value waits for them). */
export function usePreferencesReady() {
  const { isSuccess, isError } = usePreferences();
  return isSuccess || isError;
}

export function useResetPreferences() {
  const client = useQueryClient();
  return async () => {
    await api.del("/account/preferences");
    client.setQueryData(PREFERENCES_KEY, {});
  };
}

const sameValue = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** A check for usePreference: one of `allowed`. */
export const oneOf =
  <T extends string | number>(allowed: readonly T[]) =>
  (value: unknown): value is T =>
    allowed.includes(value as T);

/** A check for usePreference: a list of texts. */
export const textList = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every((item) => typeof item === "string");
