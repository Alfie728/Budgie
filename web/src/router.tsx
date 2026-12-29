import {
  createRootRoute,
  createRoute,
  createRouter,
  Link,
  redirect,
  type RouterHistory,
} from "@tanstack/react-router";
import { Layout } from "./components/layout";
import { ThreadPage } from "./components/thread-page";
import { readSearch } from "./lib/panel";

function NotFound() {
  return (
    <main className="p-6 lg:col-span-2">
      <h1 className="text-xl font-semibold">There is no page at this address</h1>
      <Link
        to="/t/$key"
        params={{ key: "current" }}
        search={{}}
        className="text-cere underline underline-offset-2"
      >
        Go to this cycle
      </Link>
    </main>
  );
}

const root = createRootRoute({ component: Layout, notFoundComponent: NotFound });

const home = createRoute({
  getParentRoute: () => root,
  path: "/",
  beforeLoad: () => {
    // oxlint-disable-next-line typescript/only-throw-error -- how this router redirects
    throw redirect({ to: "/t/$key", params: { key: "current" }, search: {}, replace: true });
  },
});

const thread = createRoute({
  getParentRoute: () => root,
  path: "/t/$key",
  validateSearch: readSearch,
  component: ThreadPage,
});

const routeTree = root.addChildren([home, thread]);

export function makeRouter(history?: RouterHistory) {
  return createRouter({ routeTree, ...(history ? { history } : {}) });
}

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof makeRouter>;
  }
}
