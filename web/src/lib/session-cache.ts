// What the browser keeps of the answers belongs to the session it was asked in: it is dropped when that session ends
// and before another begins, so nobody sees the pages of the person who used this browser before.

import type { QueryClient } from "@tanstack/react-query";
import { keys } from "@/api/queries";
import type { Session } from "@/api/types";

function forget(client: QueryClient) {
  client.removeQueries({ predicate: (query) => query.queryKey[0] !== keys.session[0] });
  client.getMutationCache().clear();
}

/** A session begins: `me` is the answer to signing in. */
export function startSession(client: QueryClient, me: Session) {
  forget(client);
  client.setQueryData(keys.session, me);
}

/** The session ended (signed out, or the panel answered 401). Without one, nothing changes: a wrong password at
 *  sign-in is a 401 too. */
export function endSession(client: QueryClient) {
  if (client.getQueryData(keys.session)) forget(client);
  client.setQueryData(keys.session, null);
}
