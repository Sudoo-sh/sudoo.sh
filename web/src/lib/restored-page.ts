// The browser's back/forward cache can hand back a page exactly as it was left, with its data on screen, even
// after signing out. When a page comes back from it ("pageshow" with persisted), everything it holds is dropped
// and asked again: the session first, so a signed-out person lands on the sign-in page and sees nothing else.

type Resettable = { resetQueries: () => unknown };
type Pageshow = { persisted?: boolean };
type Target = { addEventListener: (type: "pageshow", listener: (event: Pageshow) => void) => void };

export function watchRestoredPages(client: Resettable, target: Target = window as unknown as Target) {
  target.addEventListener("pageshow", (event) => {
    if (event.persisted) void client.resetQueries();
  });
}
