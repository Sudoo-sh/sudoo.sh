// One row of a settings list (Settings, a project's and an instance's Settings tabs, Account): the title and the
// explanation on one side, the control on the other. The row names its control: the title is the control's name and
// the explanation its description (aria-labelledby / aria-describedby), so a screen reader reads "Auto-update, switch,
// on" and the sentence under it instead of "switch". Input, Switch and SelectBox read the names from here by themselves.

import { createContext, useContext, useId, type HTMLAttributes, type ReactNode } from "react";

export interface FieldNames {
  /** the id of the element whose text names the control */
  labelledBy?: string;
  /** the ids (space separated) of the elements whose text describes the control */
  describedBy?: string;
}

const FieldNamesContext = createContext<FieldNames>({});

/** Gives the controls inside the names of the words beside them; `{}` stops a row's names from reaching further. */
export const FieldNamesProvider = FieldNamesContext.Provider;

/** The names the surrounding row gives its control (none outside a row). */
export const useFieldNames = () => useContext(FieldNamesContext);

/** The aria attributes of a control in a row: its own aria-label or aria-labelledby wins over the row's title, and the
 *  row's description comes after the control's own. */
export function useNamedBy(own: { "aria-label"?: string; "aria-labelledby"?: string; "aria-describedby"?: string }): {
  "aria-labelledby"?: string;
  "aria-describedby"?: string;
} {
  const row = useFieldNames();
  const named = own["aria-label"] || own["aria-labelledby"];
  const described = [own["aria-describedby"], row.describedBy].filter(Boolean).join(" ") || undefined;
  return {
    "aria-labelledby": named ? own["aria-labelledby"] : row.labelledBy,
    "aria-describedby": described,
  };
}

/** The ids of a row's title and explanations: from `base` when given (stable, as `setting-<key>`), else React's own. */
export function rowIds(base: string, count: number) {
  return {
    name: `${base}-name`,
    descriptions: Array.from({ length: count }, (_, i) => `${base}-desc${i ? i + 1 : ""}`),
  };
}

export function SettingRow({
  name,
  tags,
  description,
  more,
  idBase,
  className,
  children,
  ...rest
}: {
  /** the row's title, the control's name */
  name: ReactNode;
  /** small tags after the title (not part of the name) */
  tags?: ReactNode;
  /** one explanation or several (each its own line), the control's description */
  description?: ReactNode | ReactNode[];
  /** more under the explanations, not read with the control (the .env line on Settings) */
  more?: ReactNode;
  /** the start of the ids of the title and explanations, for stable ids (`setting-<key>`) */
  idBase?: string;
  className?: string;
  /** the control */
  children?: ReactNode;
} & Omit<HTMLAttributes<HTMLDivElement>, "children">) {
  const auto = useId();
  const descriptions = (Array.isArray(description) ? description : [description]).filter(
    (d) => d !== undefined && d !== null && d !== false,
  );
  const ids = rowIds(idBase ?? `row${auto.replace(/:/g, "")}`, descriptions.length);
  return (
    <div className={className ? `settings-row ${className}` : "settings-row"} {...rest}>
      <div>
        <div className="name">
          <span id={ids.name}>{name}</span>
          {tags}
        </div>
        {descriptions.map((text, i) => (
          <div className="desc" id={ids.descriptions[i]} key={i}>
            {text}
          </div>
        ))}
        {more}
      </div>
      <FieldNamesProvider value={{ labelledBy: ids.name, describedBy: ids.descriptions.join(" ") || undefined }}>
        {children}
      </FieldNamesProvider>
    </div>
  );
}
