// The floating "+" at the bottom of the page's inline-end side (the left in Arabic) that opens into New project and
// New instance, on the Overview and on a project's pages: only the choices the person may use, nothing without any.
// Its look and its place (and the room the page keeps for it) are in styles/_effects.scss.

import { FolderPlus, Plus } from "lucide-react";
import { PlusMenu, type PlusMenuItem } from "@/components/app/effects";
import { useOdoo } from "@/components/Session";
import { useCan } from "@/components/Shell";
import { useT } from "@/i18n";
import dashboard from "@/i18n/dashboard";

export function CreateMenu() {
  const t = useT(dashboard).overview;
  const can = useCan();
  const { offered } = useOdoo(); // a project is made on its own for Odoo only; another one comes with its instance
  const items: PlusMenuItem[] = [
    ...(offered && can("projects.manage")
      ? [{ key: "project", label: t.newProject, to: "/projects/new", icon: <FolderPlus /> }]
      : []),
    ...(can("instances.create") ? [{ key: "instance", label: t.newInstance, to: "/new", icon: <Plus /> }] : []),
  ];
  if (!items.length) return null;
  return <PlusMenu className="create-menu" label={t.create} items={items} />;
}
