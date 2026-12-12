import { usePreferences, useSavePreferences } from "./preferences";
import { readHistory, SEARCH_HISTORY_KEY, type HistoryEntry } from "./search-history";

export function useSearchHistory() {
  const { data, isSuccess } = usePreferences();
  const save = useSavePreferences();
  const history = readHistory(data?.[SEARCH_HISTORY_KEY]);
  return {
    ...history,
    ready: isSuccess,
    setEnabled: (enabled: boolean) => save({ [SEARCH_HISTORY_KEY]: { enabled, entries: [] } }),
    setEntries: (entries: HistoryEntry[]) => {
      if (history.enabled && isSuccess) save({ [SEARCH_HISTORY_KEY]: { enabled: true, entries } });
    },
  };
}
