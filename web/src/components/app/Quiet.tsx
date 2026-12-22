// Something decorative: when it fails (its file cannot be loaded, its drawing breaks), it is left out and the page
// goes on as if it was never there.

import { Component, type ReactNode } from "react";

export class Quiet extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    return this.state.failed ? null : this.props.children;
  }
}
