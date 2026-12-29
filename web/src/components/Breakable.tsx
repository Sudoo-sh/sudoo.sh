import { Fragment } from "react";

/** A path, an address or a name with underscores, allowed to break after its separators rather than inside a word. */
export function Breakable({ text }: { text: string }) {
  return text.split(/(?<=[/_@:?&=])(?![/\s])|(?<=[a-z]\.)(?=[a-z])/i).map((piece, i) => (
    <Fragment key={i}>
      {i > 0 && <wbr />}
      {piece}
    </Fragment>
  ));
}
