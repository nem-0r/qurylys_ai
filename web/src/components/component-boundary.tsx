"use client";
import { Component, type ReactNode } from "react";
import { ErrorState } from "./feedback";

/** Isolate a viewer failure so the rest of the workspace stays usable. */
export class ComponentBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed
      ? <ErrorState retry={() => this.setState({ failed: false })} />
      : this.props.children;
  }
}
