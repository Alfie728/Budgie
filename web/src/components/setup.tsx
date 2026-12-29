import type { ReactNode } from "react";
import { Notice } from "./notice";

/** Holds the place of the setup page (decision 143). */
export function Setup({ budgeted, tabs }: { budgeted: boolean | undefined; tabs: ReactNode }) {
  return (
    <div className="@container space-y-5">
      <h1 className="headline">Setup</h1>
      <Notice title="You can't set your budget here yet">
        This page will hold your budget and savings goal.
        {budgeted === true && " The ones you have still apply."}
        {budgeted === false && " Until then, Budgie shows what you spent."}
      </Notice>
      {tabs}
    </div>
  );
}
