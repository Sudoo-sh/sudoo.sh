import { useMe } from "@/components/Session";
import { usePreferences, useSavePreferences } from "./preferences";
import { PANEL_DEFAULTS, readHistory, SEARCH_HISTORY_KEY, type HistoryEntry } from "./search-history";

export function useSearchHistory() {
  const { data, isSuccess } = usePreferences();
  const save = useSavePreferences();
  const panel = useMe()?.search_history ?? PANEL_DEFAULTS;
  const history = readHistory(data?.[SEARCH_HISTORY_KEY], panel);
  return {
    ...history,
    ready: isSuccess,
    setEnabled: (enabled: boolean) => save({ [SEARCH_HISTORY_KEY]: { enabled, entries: [] } }),
    // the person's own choice is kept as it is (null: they never chose, the panel's default applies)
    setEntries: (entries: HistoryEntry[]) => {
      if (history.enabled && isSuccess) save({ [SEARCH_HISTORY_KEY]: { enabled: history.choice, entries } });
    },
  };
}
