// Pages load when first opened (one small file each), so the first visit downloads only what the page it shows
// needs: the sign-in page neither the panel's frame (Shell) nor the charts (Chart.js, with the dashboard). Each
// page names the permission it needs; the backend checks it again on every request.

import type { ComponentType } from "react";
import { createBrowserRouter, Navigate, type RouteObject } from "react-router";
import type { Permission } from "./api/types";
import { RequirePermission, RequireSession } from "./components/Session";
import { Spinner } from "./components/app/basics";
import { RouteError } from "./components/Problems";
import { GitHubReturnPage, LoginPage } from "./pages/Login";

function page<M>(load: () => Promise<M>, pick: (module: M) => ComponentType, permission?: Permission) {
  return async () => {
    if (!permission) return { Component: pick(await load()) };
    // a role without the permission sees why, on the page it opened (a link or a bookmark), not the Overview
    const [Page, { NotAllowedPage }] = await Promise.all([load().then(pick), import("./pages/NotFound")]);
    return {
      Component: () => (
        <RequirePermission permission={permission} fallback={<NotAllowedPage />}>
          <Page />
        </RequirePermission>
      ),
    };
  };
}

// shown while the first page's code loads, only when that takes longer than 150 ms (the spinner's own delay)
const loading = (
  <div style={{ display: "grid", placeItems: "center", height: "100vh" }}>
    <Spinner />
  </div>
);

// every page that fails to load or draw shows the error screen (components/Problems.tsx), never a blank page
export const routes: RouteObject[] = [
  { path: "/login", element: <LoginPage /> },
  // where GitHub sends the browser back after "Continue with GitHub" or linking a GitHub account (auth/github.py)
  { path: "/login/github", element: <GitHubReturnPage /> },
  {
    path: "/request-access",
    lazy: page(
      () => import("./pages/RequestAccess"),
      (m) => m.RequestAccessPage,
    ),
    hydrateFallbackElement: loading,
  },
  {
    path: "/invite",
    lazy: page(
      () => import("./pages/Invite"),
      (m) => m.InvitePage,
    ),
    hydrateFallbackElement: loading,
  },
  // a project's public status page: read without signing in (status/pages.py)
  {
    path: "/status/:token",
    lazy: page(
      () => import("./pages/PublicStatus"),
      (m) => m.PublicStatusPage,
    ),
    hydrateFallbackElement: loading,
  },
  {
    path: "/setup",
    lazy: page(
      () => import("./pages/Setup"),
      (m) => m.SetupPage,
    ),
    hydrateFallbackElement: loading,
  },
  {
    element: <RequireSession />,
    hydrateFallbackElement: loading,
    children: [
      {
        path: "/change-password",
        lazy: page(
          () => import("./pages/Setup"),
          (m) => m.ChangePasswordPage,
        ),
      },
      {
        path: "/setup-second-factor",
        lazy: page(
          () => import("./pages/Account"),
          (m) => m.SetupSecondFactorPage,
        ),
      },
      {
        path: "/licence",
        lazy: page(
          () => import("./pages/Licence"),
          (m) => m.LicencePage,
        ),
      },
      {
        lazy: async () => ({ Component: (await import("./components/Frame")).Frame }),
        children: [
          {
            path: "/",
            lazy: page(
              () => import("./pages/Dashboard"),
              (m) => m.DashboardPage,
            ),
          },
          // the former All instances list: old links and bookmarks go to Projects (instances are inside their project)
          { path: "/instances", element: <Navigate to="/projects" replace /> },
          {
            path: "/projects",
            lazy: page(
              () => import("./pages/Projects"),
              (m) => m.ProjectsPage,
            ),
          },
          {
            path: "/recently-deleted",
            lazy: page(
              () => import("./pages/RecentlyDeleted"),
              (m) => m.RecentlyDeletedPage,
              "instances.view",
            ),
          },
          {
            path: "/products",
            lazy: page(
              () => import("./pages/Products"),
              (m) => m.ProductsPage,
              "instances.view",
            ),
          },
          {
            path: "/products/:id",
            lazy: page(
              () => import("./pages/Products"),
              (m) => m.ProductPage,
              "instances.view",
            ),
          },
          {
            path: "/starter-data",
            lazy: page(
              () => import("./pages/StarterData"),
              (m) => m.StarterDataPage,
              "instances.view",
            ),
          },
          {
            path: "/starter-data/:id",
            lazy: page(
              () => import("./pages/StarterData"),
              (m) => m.StarterTemplatePage,
              "instances.view",
            ),
          },
          {
            path: "/projects/new",
            lazy: page(
              () => import("./pages/Projects"),
              (m) => m.NewProjectPage,
              "projects.manage",
            ),
          },
          {
            path: "/projects/:id",
            lazy: page(
              () => import("./pages/Projects"),
              (m) => m.ProjectPage,
            ),
            // Branch and tab URLs share the same mounted project layout and query.
            children: [
              // A branch name may hold "/". branchPath encodes it as a single segment.
              { path: "branches/:branch/:view?" },
              { path: ":tab" },
            ],
          },
          {
            path: "/i/:name/:tab?",
            lazy: page(
              () => import("./pages/Instance"),
              (m) => m.InstancePage,
            ),
          },
          {
            path: "/new",
            lazy: page(
              () => import("./pages/NewInstance"),
              (m) => m.NewInstancePage,
              "instances.create",
            ),
          },
          {
            path: "/settings",
            lazy: page(
              () => import("./pages/Settings"),
              (m) => m.SettingsPage,
              "settings.manage",
            ),
          },
          {
            path: "/settings/selling/approval-layers",
            lazy: page(
              () => import("./pages/SellingSettings"),
              (m) => m.ApprovalLayersPage,
              "orders.manage",
            ),
          },
          {
            path: "/settings/company",
            lazy: page(
              () => import("./pages/SellingSettings"),
              (m) => m.CompanySettingsPage,
              "orders.manage",
            ),
          },
          {
            path: "/email-templates",
            lazy: page(
              () => import("./pages/EmailTemplates"),
              (m) => m.EmailTemplatesPage,
              "mail.manage",
            ),
          },
          {
            path: "/plugins/:tab?/:plugin?",
            lazy: page(
              () => import("./pages/Plugins"),
              (m) => m.PluginsPage,
              "plugins.view",
            ),
          },
          {
            path: "/accounts",
            lazy: page(
              () => import("./pages/Accounts"),
              (m) => m.AccountsPage,
              "accounts.manage",
            ),
          },
          {
            path: "/teams",
            lazy: page(
              () => import("./premium/pages"),
              (m) => m.TeamsRoute,
              "teams.manage",
            ),
          },
          {
            path: "/tokens",
            lazy: page(
              () => import("./pages/Tokens"),
              (m) => m.TokensPage,
              "tokens.manage",
            ),
          },
          {
            path: "/maintenance",
            lazy: page(
              () => import("./pages/Maintenance"),
              (m) => m.MaintenancePage,
              "instances.view",
            ),
          },
          {
            path: "/updates",
            lazy: page(
              () => import("./pages/Updates"),
              (m) => m.UpdatesPage,
              "updates.manage",
            ),
          },
          // selling (pages/Orders.tsx...): a layer member or a specialist may have no permission of their own, so
          // the server decides what each sees; subscriptions need subscriptions.manage
          {
            path: "/orders",
            lazy: page(
              () => import("./pages/Orders"),
              (m) => m.OrdersPage,
            ),
          },
          {
            path: "/orders/:id",
            lazy: page(
              () => import("./pages/Orders"),
              (m) => m.OrderPage,
            ),
          },
          {
            path: "/demos",
            lazy: page(
              () => import("./pages/Demos"),
              (m) => m.DemosPage,
            ),
          },
          {
            path: "/subscriptions",
            lazy: page(
              () => import("./pages/Subscriptions"),
              (m) => m.SubscriptionsPage,
              "subscriptions.manage",
            ),
          },
          {
            path: "/suggestions",
            lazy: page(
              () => import("./pages/Suggestions"),
              (m) => m.SuggestionsPage,
            ),
          },
          {
            path: "/backups",
            lazy: page(
              () => import("./pages/Backups"),
              (m) => m.BackupsPage,
              "backups.manage",
            ),
          },
          {
            path: "/support-access",
            lazy: page(
              () => import("./premium/pages"),
              (m) => m.SupportAccessRoute,
              "support_access.manage",
            ),
          },
          {
            path: "/servers/*",
            lazy: page(
              () => import("./premium/pages"),
              (m) => m.ServersRoute,
              "servers.manage",
            ),
          },
          {
            path: "/customise",
            lazy: page(
              () => import("./pages/Customise"),
              (m) => m.CustomisePage,
              "ui.customise",
            ),
          },
          {
            path: "/activity",
            lazy: page(
              () => import("./pages/Audit"),
              (m) => m.AuditPage,
              "audit.view",
            ),
          },
          {
            path: "/github/app/:step",
            lazy: page(
              () => import("./pages/GitHub"),
              (m) => m.GitHubReturnPage,
              "settings.manage",
            ),
          },
          {
            path: "/github",
            lazy: page(
              () => import("./pages/GitHub"),
              (m) => m.GitHubPage,
              "github.manage",
            ),
          },
          {
            path: "/account",
            lazy: page(
              () => import("./pages/Account"),
              (m) => m.AccountPage,
            ),
          },
          // the same page, opened at the preferences (its own name in the breadcrumb and the tab's title)
          {
            path: "/account/preferences",
            lazy: page(
              () => import("./pages/Account"),
              (m) => m.AccountPage,
            ),
          },
          {
            path: "/help/*",
            lazy: page(
              () => import("./pages/Help"),
              (m) => m.HelpPage,
            ),
          },
          // a page a premium feature adds (premium/), else "not found"
          {
            path: "*",
            lazy: page(
              () => import("./premium/pages"),
              (m) => m.PremiumOrNotFound,
            ),
          },
        ],
      },
    ],
  },
];

export const router = createBrowserRouter(routes.map((route) => ({ errorElement: <RouteError />, ...route })));
