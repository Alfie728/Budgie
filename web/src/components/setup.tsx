import type { ReactNode } from "react";
import { Notice } from "./notice";

/** Holds the place of the setup page (decision 143). */
export function Setup({ budgeted, tabs }: { budgeted: boolean; tabs: ReactNode }) {
  return (
    <div className="@container space-y-5">
      <h1 className="headline">Setup</h1>
      <Notice title="You can't set your budget here yet">
        {budgeted
          ? "This page will let you change your budget and savings goal. The ones you have still apply."
          : "This page will set your budget and savings goal. Until then, Budgie shows what you spent."}
      </Notice>
      {tabs}
    </div>
  );
}
