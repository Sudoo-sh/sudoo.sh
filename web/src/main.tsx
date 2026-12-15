import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "./styles/globals.css";
import "./styles/main.scss";
import "./styles/fonts.scss";

import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode, startTransition, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router";
import { ApiError } from "./api/client";
import { keys } from "./api/queries";
import { ToastProvider } from "./components/app/overlay";
import { ConfirmHost } from "./components/ConfirmDialog";
import { AppErrorBoundary } from "./components/Problems";
import { DirectionProvider } from "./components/ui/direction";
import { dirOf, isLocale, setLocale, signedOutChoice, useLocale } from "./i18n";
import { followNavigationKind } from "./lib/navigation";
import { watchRestoredPages } from "./lib/restored-page";
import { shouldRetry } from "./lib/retry";
import { installTabsWheel } from "./lib/tabs-wheel";
import { applyTheme, storedTheme } from "./lib/theme";
import { router } from "./router";

// The demo build (npm run build:demo) answers every request in the browser, with sample data. In every other build
// this condition is false when the code is built, so the demo's module is left out entirely.
const demo = import.meta.env.MODE === "demo" ? await import("./demo") : null;
demo?.start();

applyTheme(storedTheme());
followNavigationKind(router);
installTabsWheel(); // a row of tabs too long for its width scrolls sideways with the mouse wheel

const signedOut = (error: unknown) => {
  if (error instanceof ApiError && error.status === 401) client.setQueryData(keys.session, null);
};
const client: QueryClient = new QueryClient({
  queryCache: new QueryCache({ onError: signedOut }),
  mutationCache: new MutationCache({ onError: signedOut }),
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      retry: shouldRetry,
    },
  },
});

watchRestoredPages(client);

// The language: the signed-in account's (GET /session), or before signing in the server's default when neither this
// browser nor a cookie names one (i18n/locale.ts).
client.getQueryCache().subscribe((event) => {
  if (event.type !== "updated" || event.action.type !== "success") return;
  const [key] = event.query.queryKey;
  const data = event.query.state.data as { language?: unknown; default_language?: unknown } | null | undefined;
  if (key === "session" && isLocale(data?.language)) setLocale(data.language);
  else if ((key === "setup" || key === "contact") && isLocale(data?.default_language) && !signedOutChoice())
    setLocale(data.default_language, false);
});

/** Every page drawn anew in the chosen language (state in the query cache and the toasts is kept); the shadcn
 *  components (Radix) told the reading direction, for their menus, lists, sheets and keyboard. */
function LocaleRoot({ children }: { children: ReactNode }) {
  const locale = useLocale();
  return (
    <DirectionProvider key={locale} dir={dirOf(locale)}>
      {children}
    </DirectionProvider>
  );
}

// The demo answers what the frame draws above every page before the first render (src/demo: prime).
if (demo) await demo.prime(client);

// In the demo the first render is a transition: its first screen is already drawn from the page (demo/first-screen.html),
// so React renders the app in slices and lets the browser breathe between them instead of in one long task. The panel
// draws at once, as before: there the first render is the first paint.
const root = createRoot(document.getElementById("root")!);
const app = (
  <StrictMode>
    <QueryClientProvider client={client}>
      <ToastProvider>
        <LocaleRoot>
          <AppErrorBoundary>
            {demo && <demo.DemoBanner router={router} />}
            <RouterProvider router={router} />
            <ConfirmHost />
          </AppErrorBoundary>
        </LocaleRoot>
      </ToastProvider>
    </QueryClientProvider>
  </StrictMode>
);
if (demo) startTransition(() => root.render(app));
else root.render(app);
