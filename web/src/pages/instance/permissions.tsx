// What the caller may do in one instance (pages/Instance.tsx and its tabs): the role, narrowed by the project's access
// and the branch's lock.

import { useInstancePermissions } from "@/api/queries";
import { type Instance, type Permission } from "@/api/types";
import { useCan } from "@/components/Shell";

/** What the caller may do in this instance: their role, narrowed by the project's access and the branch's lock. */
export function useCanIn(instance: Instance | undefined) {
  const roleCan = useCan();
  const { data } = useInstancePermissions(
    instance?.name ?? "",
    JSON.stringify([instance?.lock ?? null, instance?.client_access ?? null]),
  );
  return (permission: Permission) => roleCan(permission) && (!data || data.includes(permission));
}
