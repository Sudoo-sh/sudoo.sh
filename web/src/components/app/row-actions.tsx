// The actions of a row that has buttons instead of a "..." menu (a project's card, a backup): listed once, drawn as
// the row's buttons and as the items of its right-click menu (row-menu.tsx).

import { Fragment, type ReactNode } from "react";
import { Link } from "react-router";
import { Button } from "./basics";
import { MenuItem } from "./overlay";

export interface RowAction {
  id: string;
  /** its words in the menu, and on the button unless `button.words` says otherwise */
  label: string;
  icon: ReactNode;
  /** a page of the panel, or an address (`download`: a file; `newTab`: opened beside this one), or what it does */
  to?: string;
  href?: string;
  download?: boolean;
  newTab?: boolean;
  run?: () => void;
  disabled?: boolean;
  danger?: boolean;
  /** how the row's button differs: other words (null: the icon alone), a full name for screen readers, no icon */
  button?: { variant?: "soft" | "ghost"; words?: ReactNode; name?: string; title?: string; icon?: false };
}

const anchor = (action: RowAction) => ({
  href: action.href,
  download: action.download || undefined,
  ...(action.newTab ? { target: "_blank", rel: "noreferrer" } : {}),
});

export function ActionButton({ action }: { action: RowAction }) {
  const { variant = "ghost", words = action.label, name, title, icon } = action.button ?? {};
  const shown = icon === false ? null : action.icon;
  const look = { variant, size: "sm" as const };
  if (action.to || action.href) {
    const inside = words === null ? shown : <>{shown} {words}</>; // prettier-ignore
    return (
      <Button asChild {...look}>
        {action.to ? (
          <Link to={action.to} viewTransition aria-label={name} title={title}>
            {inside}
          </Link>
        ) : (
          <a {...anchor(action)} aria-label={name} title={title}>
            {inside}
          </a>
        )}
      </Button>
    );
  }
  return (
    <Button
      {...look}
      icon={shown}
      disabled={action.disabled}
      aria-label={name ?? (words === null ? action.label : undefined)}
      title={title}
      onClick={action.run}
    >
      {words}
    </Button>
  );
}

/** The row's buttons; `spaced` in a cell of a table, where only a space keeps them apart. */
export const ActionButtons = ({ actions, spaced }: { actions: RowAction[]; spaced?: boolean }) =>
  actions.map((action, index) => (
    <Fragment key={action.id}>
      {spaced && index > 0 && " "}
      <ActionButton action={action} />
    </Fragment>
  ));

/** The same actions as the items of a menu; nothing for a row without any. */
export const actionItems = (actions: RowAction[]) =>
  actions.length
    ? () =>
        actions.map((action) => (
          <MenuItem
            key={action.id}
            danger={action.danger}
            disabled={action.disabled}
            asChild={!action.run}
            onSelect={action.run}
          >
            {action.to ? (
              <Link to={action.to} viewTransition>
                {action.icon} {action.label}
              </Link>
            ) : action.href ? (
              <a {...anchor(action)}>
                {action.icon} {action.label}
              </a>
            ) : (
              <>
                {action.icon} {action.label}
              </>
            )}
          </MenuItem>
        ))
    : undefined;
