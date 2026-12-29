import { Outlet } from "@tanstack/react-router";

/** The money, and the chat beside it. A narrow screen scrolls as one page, with no fixed parts. */
export function Layout() {
  return (
    <div className="flex min-h-dvh flex-col lg:h-dvh">
      <Outlet />
    </div>
  );
}
