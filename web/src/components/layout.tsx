import { Outlet } from "@tanstack/react-router";
import { Menu } from "lucide-react";
import { useState } from "react";
import { useWide } from "@/lib/utils";
import { Sidebar } from "./sidebar";
import { Button } from "./ui/button";
import { Sheet } from "./ui/sheet";

function Brand() {
  return (
    <span className="flex items-center gap-2 text-lg font-bold tracking-tight">
      <img src="/budgie.svg" alt="" className="size-7" />
      Budgie
    </span>
  );
}

/** Threads, the open thread, and the panel. A narrow screen keeps only the thread. */
export function Layout() {
  const wide = useWide();
  const [open, setOpen] = useState(false);
  if (wide) {
    return (
      <div className="grid h-dvh grid-cols-[13rem_minmax(0,1fr)_minmax(25rem,30rem)]">
        <div className="flex min-h-0 flex-col bg-perch">
          <div className="px-5 pt-5 pb-1">
            <Brand />
          </div>
          <Sidebar />
        </div>
        <Outlet />
      </div>
    );
  }
  return (
    <div className="flex h-dvh flex-col">
      <header className="flex items-center gap-2 border-b border-line px-3 py-2">
        <Button variant="quiet" size="icon" aria-label="Show threads" onClick={() => setOpen(true)}>
          <Menu className="size-5" aria-hidden />
        </Button>
        <Brand />
      </header>
      <div className="flex min-h-0 flex-1 flex-col">
        <Outlet />
      </div>
      <Sheet open={open} onClose={() => setOpen(false)} side="left" title="Threads">
        <Sidebar onNavigate={() => setOpen(false)} />
      </Sheet>
    </div>
  );
}
