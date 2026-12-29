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
import { Brand, TopBar } from "./components/top-bar";
import { readSearch } from "./lib/panel";

function NotFound() {
  return (
    <>
      <TopBar>
        <Brand />
      </TopBar>
      <main className="@container space-y-4 px-4 pt-5 lg:px-10 lg:pt-7">
        <h1 className="headline">There is no page at this address</h1>
        <Link
          to="/t/$key"
          params={{ key: "current" }}
          search={{}}
          className="inline-flex min-h-11 items-center font-medium underline underline-offset-4"
        >
          Go to this cycle
        </Link>
      </main>
    </>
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
