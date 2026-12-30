import { useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  ChevronDown,
  CircleHelp,
  ChevronRight,
  ChevronsUpDown,
  DatabaseBackup,
  FolderGit2,
  FolderKanban,
  KeyRound,
  LayoutDashboard,
  LifeBuoy,
  ServerCog,
  LogOut,
  Mail,
  Menu as MenuIcon,
  Package,
  Plus,
  Puzzle,
  ScrollText,
  Settings2,
  SlidersHorizontal,
  Sprout,
  Star,
  UserRound,
  ImageUp,
  Users,
  UsersRound,
  Wrench,
  ArrowUpCircle,
} from "lucide-react";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { api } from "@/api/client";
import { useLiveEvents, type Sync } from "@/api/live";
import { keys, useInstances, useMetrics, usePluginNotices, useProjects } from "@/api/queries";
import { useT } from "@/i18n";
import tourWords from "@/i18n/tour";
import updatesDict from "@/i18n/updates";
import { askTour, type TourDef } from "@/lib/tour";
import common from "@/i18n/common";
import { percent } from "@/lib/format";
import notificationWords from "@/i18n/notifications";
import { textList, usePreference } from "@/lib/preferences";
import { Avatar } from "@/components/Avatar";
import { PictureModal } from "@/components/PictureModal";
import { NARROW, useMedia } from "@/lib/media";
import { useDirection } from "@/components/ui/direction";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { LanguageSwitch } from "./LanguageSwitch";
import { ThemeButton } from "./ThemeButton";
import { Brand } from "./app/Brand";
import { Button, Callout, MarkSpinner } from "./app/basics";
import { BackToTop } from "./BackToTop";
import { CommandButton, CommandPalette } from "./CommandPalette";
import { HelpButton } from "./HelpPanel";
import { PanelProblems } from "./Problems";
import { PageMotion } from "./PageMotion";
import { PlanBanner } from "./PlanSettings";
import { MaintenanceBanner } from "./Maintenance";
import { SalesNav, SuggestionsNav } from "./SalesNav";
import maintenanceWords from "@/i18n/maintenance";
import salesWords from "@/i18n/sales";
import { PremiumSlot, usePremiumRoutes } from "@/premium/components";
import { Menu, MenuItem, MenuSeparator, useToast } from "./app/overlay";
import { NotificationBell } from "./NotificationCentre";
import { Notifier } from "./Notifier";

import { Tour } from "./Tour";
import { PanelColours } from "./Colours";
import { VisualEffects, VisualEffectsMenu } from "./VisualEffects";
import { useCan, useMe } from "./Session";
import { useOdoo } from "@/lib/odoo";
import {
  CustomiseButton,
  LayoutProvider,
  PartControls,
  useAreaOrder,
  useDropTarget,
  useLayout,
  useRenamed,
} from "./Customise";
import layoutWords from "@/i18n/ui-layout";
import { isHidden, renamed } from "@/lib/ui-layout";
import { AREAS, MENU_AREAS, type Area } from "@/lib/ui-layout-registry";
import { useLocale } from "@/i18n";
import { BRAND, useDocumentTitle } from "@/lib/page-title";
import { partOfAddress, pathPart } from "@/lib/path-part";
import { PageTitle } from "@/components/app/effects";

export { RequirePermission, RequireSession, useCan, useMe } from "./Session";

export function useSignOut() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  const t = useT(common).nav;
  return async () => {
    await api.del("/session").catch(() => undefined);
    client.setQueryData(keys.session, null);
    client.clear();
    navigate("/login");
    toast("info", t.signedOut);
  };
}

/** What the sidebar knows of its items (for Favourites) and of its groups (folded or open), kept per person. */
interface NavState {
  favourites: string[];
  toggleFavourite: (path: string) => void;
  folded: string[];
  toggleFold: (group: string) => void;
  register: (path: string, entry: NavEntry) => () => void;
  /** the items drawn now, by path: only pages the person may open can be favourites */
  entries: Map<string, NavEntry>;
  /** drawing the Favourites group: its items are copies, not registered again */
  copy?: boolean;
}
interface NavEntry {
  icon: ReactNode;
  label: ReactNode;
  end?: boolean;
  count?: number;
}
const NavContext = createContext<NavState | null>(null);
/** The area of the menu group being drawn (lib/ui-layout-registry.ts): its items can be hidden, renamed, moved. */
const NavArea = createContext<Area | null>(null);

/** An item's place in its group, as the layout orders it (CSS order: the items stay where the code draws them). */
function useNavOrder(area: Area | null, id: string): number | undefined {
  const order = useAreaOrder(area ?? AREAS.workspace);
  if (!area) return undefined;
  const index = order.indexOf(id);
  return index < 0 ? order.length + 1 : index + 1;
}

export function NavItem({
  to,
  icon,
  children,
  end,
  count,
  tour,
}: {
  tour?: string;
  to: string;
  icon: ReactNode;
  children: ReactNode;
  end?: boolean;
  count?: number;
}) {
  const nav = useContext(NavContext);
  const area = useContext(NavArea);
  const layout = useLayout();
  const t = useT(notificationWords).sidebar;
  const id = `menu:${to}`;
  const original = typeof children === "string" ? children : to;
  const label = useRenamed(id, original);
  const shown = typeof children === "string" ? label : children;
  const hidden = !nav?.copy && isHidden(layout.rules, id);
  const register = nav && !nav.copy && !hidden ? nav.register : null;
  const name = label;
  const place = useNavOrder(nav?.copy ? null : area, id);
  const drop = useDropTarget(area ?? AREAS.workspace, id);
  useEffect(() => {
    if (!register) return;
    return register(to, { icon, label: shown, end, count });
    // the item's words and count: its icon does not change
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [register, to, name, end, count]);
  if (hidden && !layout.editing) return null;
  const link = (
    <NavLink
      to={to}
      end={end}
      data-tour={nav?.copy ? undefined : tour}
      viewTransition
      className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
    >
      {icon}
      <span>{shown}</span>
      {count != null && <span className="count">{count}</span>}
    </NavLink>
  );
  if (!nav) return link;
  const starred = nav.favourites.includes(to);
  const editing = layout.editing && area && !nav.copy;
  return (
    <div
      className="nav-item"
      style={place !== undefined ? { order: place } : undefined}
      data-hidden={editing && hidden ? true : undefined}
      {...(editing ? drop : {})}
    >
      {link}
      {editing && <PartControls area={area} id={id} name={original} />}
      <button
        type="button"
        className="nav-star"
        aria-pressed={starred}
        aria-label={starred ? t.remove(name) : t.add(name)}
        title={starred ? t.remove(name) : t.add(name)}
        onClick={() => nav.toggleFavourite(to)}
      >
        <Star />
      </button>
    </div>
  );
}

/** A group of the sidebar (Workspace, Selling, Operations, Administration, Favourites): its name folds and unfolds
 *  it, kept for the person. */
export function NavGroup({ id, title, children }: { id: string; title: ReactNode; children: ReactNode }) {
  const nav = useContext(NavContext);
  const layout = useLayout();
  const t = useT(notificationWords).sidebar;
  const partId = `menu-group:${id}`;
  const area = MENU_AREAS[id] ?? null;
  const original = typeof title === "string" ? title : id;
  const renamedTitle = useRenamed(partId, original);
  const groups = useAreaOrder(AREAS.menuGroups);
  const drop = useDropTarget(AREAS.menuGroups, partId);
  if (!nav)
    return (
      <>
        <div className="nav-group">{title}</div>
        <nav>{children}</nav>
      </>
    );
  const customisable = !nav.copy && area !== null;
  const hidden = customisable && isHidden(layout.rules, partId);
  if (hidden && !layout.editing) return null;
  const folded = nav.folded.includes(id);
  const name = customisable ? renamedTitle : original;
  const shownTitle = customisable && typeof title === "string" ? renamedTitle : title;
  const editing = customisable && layout.editing;
  const place = customisable ? groups.indexOf(partId) + 1 : 0;
  return (
    <div
      className="nav-section"
      style={{ order: place }}
      data-hidden={editing && hidden ? true : undefined}
      {...(editing ? drop : {})}
    >
      {editing && (
        <div className="nav-section-controls">
          <PartControls area={AREAS.menuGroups} id={partId} name={original} />
        </div>
      )}
      <button
        type="button"
        className="nav-group"
        aria-expanded={!folded}
        aria-controls={`nav-group-${id}`}
        title={folded ? t.unfold(name) : t.fold(name)}
        onClick={() => nav.toggleFold(id)}
      >
        <ChevronDown aria-hidden="true" />
        {shownTitle}
      </button>
      <nav id={`nav-group-${id}`} hidden={folded && !editing} aria-label={name}>
        <NavArea.Provider value={customisable ? area : null}>{children}</NavArea.Provider>
      </nav>
    </div>
  );
}

function useNavState(): NavState {
  const [favourites, setFavourites] = usePreference<string[]>("sidebar.favourites", [], textList);
  const [folded, setFolded] = usePreference<string[]>("sidebar.folded", [], textList);
  const [, setVersion] = useState(0);
  const entries = useMemo(() => new Map<string, NavEntry>(), []);
  const register = useCallback(
    (path: string, entry: NavEntry) => {
      entries.set(path, entry);
      setVersion((v) => v + 1);
      return () => {
        if (entries.get(path) === entry) entries.delete(path);
        setVersion((v) => v + 1);
      };
    },
    [entries],
  );
  const toggle = (list: string[], value: string) =>
    list.includes(value) ? list.filter((item) => item !== value) : [...list, value];
  return {
    favourites,
    folded,
    register,
    toggleFavourite: (path) => setFavourites(toggle(favourites, path).slice(-30)),
    toggleFold: (group) => setFolded(toggle(folded, group).slice(-20)),
    entries,
  };
}

/** The pages the person starred, at the top of the sidebar (only those they may still open). */
function Favourites({ nav }: { nav: NavState }) {
  const t = useT(notificationWords).sidebar;
  const shown = nav.favourites.filter((path) => nav.entries.has(path));
  if (!shown.length) return null;
  return (
    <NavContext.Provider value={{ ...nav, copy: true }}>
      <NavGroup id="favourites" title={t.favourites}>
        {shown.map((path) => {
          const entry = nav.entries.get(path)!;
          return (
            <NavItem key={path} to={path} icon={entry.icon} end={entry.end} count={entry.count}>
              {entry.label}
            </NavItem>
          );
        })}
      </NavGroup>
    </NavContext.Provider>
  );
}

function Sidebar() {
  const me = useMe();
  const can = useCan();
  const odoo = useOdoo().shown; // products and starter data are Odoo modules and Odoo databases
  const { data: projects } = useProjects();
  const signOut = useSignOut();
  const [picture, setPicture] = useState(false);
  const all = useT(common);
  const t = all.nav;
  const maintenance = useT(maintenanceWords).nav;
  const updatesWords = useT(updatesDict);
  const operations = can("backups.manage") || can("audit.view") || can("github.manage");
  // a page a premium feature adds to the menu (only Servers so far; Teams and Support access are always listed)
  const servers = usePremiumRoutes().some(({ route }) => route.path === "/servers");
  const administration =
    can("settings.manage") ||
    can("mail.manage") ||
    can("accounts.manage") ||
    can("teams.manage") ||
    can("tokens.manage") ||
    can("plugins.view") ||
    can("support_access.manage") ||
    can("ui.customise");
  const nav = useNavState();
  const layoutT = useT(layoutWords);
  return (
    <aside className="sidebar">
      <Brand />
      <NavContext.Provider value={nav}>
        <Favourites nav={nav} />
        <div className="nav-sections">
          <NavGroup id="workspace" title={t.workspace}>
            <NavItem to="/" end icon={<LayoutDashboard />}>
              {t.overview}
            </NavItem>
            <NavItem to="/projects" tour="nav-projects" icon={<FolderKanban />} count={projects?.projects.length}>
              {t.projects}
            </NavItem>
            {odoo && (
              <NavItem to="/products" icon={<Package />}>
                {t.products}
              </NavItem>
            )}
            {odoo && (
              <NavItem to="/starter-data" icon={<Sprout />}>
                {t.starterData}
              </NavItem>
            )}
            {can("instances.create") && (
              <NavItem to="/new" tour="nav-new-instance" icon={<Plus />}>
                {t.newInstance}
              </NavItem>
            )}
            <NavItem to="/maintenance" icon={<Wrench />}>
              {maintenance}
            </NavItem>
            {can("updates.manage") && (
              <NavItem to="/updates" icon={<ArrowUpCircle />}>
                {updatesWords.nav}
              </NavItem>
            )}
            <SuggestionsNav />
            <NavItem to="/help" tour="nav-help" icon={<BookOpen />}>
              {t.help}
            </NavItem>
          </NavGroup>
          <SalesNav />
          {operations && (
            <NavGroup id="operations" title={t.operations}>
              {can("backups.manage") && (
                <NavItem to="/backups" tour="nav-backups" icon={<DatabaseBackup />}>
                  {t.backups}
                </NavItem>
              )}
              {can("github.manage") && (
                <NavItem to="/github" icon={<FolderGit2 />}>
                  {t.github}
                </NavItem>
              )}
              {can("audit.view") && (
                <NavItem to="/activity" icon={<ScrollText />}>
                  {t.audit}
                </NavItem>
              )}
            </NavGroup>
          )}
          {administration && (
            <NavGroup id="administration" title={t.administration}>
              {can("settings.manage") && (
                <NavItem to="/settings" icon={<Settings2 />}>
                  {t.settings}
                </NavItem>
              )}
              {can("mail.manage") && (
                <NavItem to="/email-templates" icon={<Mail />}>
                  {t.emailTemplates}
                </NavItem>
              )}
              {can("plugins.view") && (
                <NavItem to="/plugins" icon={<Puzzle />}>
                  {t.plugins}
                </NavItem>
              )}
              {can("accounts.manage") && (
                <NavItem to="/accounts" icon={<Users />}>
                  {t.accounts}
                </NavItem>
              )}
              {can("teams.manage") && (
                <NavItem to="/teams" icon={<UsersRound />}>
                  {t.teams}
                </NavItem>
              )}
              {can("tokens.manage") && (
                <NavItem to="/tokens" icon={<KeyRound />}>
                  {t.tokens}
                </NavItem>
              )}
              {can("support_access.manage") && (
                <NavItem to="/support-access" icon={<LifeBuoy />}>
                  {t.supportAccess}
                </NavItem>
              )}
              {servers && can("servers.manage") && (
                <NavItem to="/servers" icon={<ServerCog />}>
                  {t.servers}
                </NavItem>
              )}
              {can("ui.customise") && (
                <NavItem to="/customise" icon={<SlidersHorizontal />}>
                  {layoutT.nav}
                </NavItem>
              )}
            </NavGroup>
          )}
        </div>
      </NavContext.Provider>
      <div className="sidebar-foot">
        <Menu
          align="left"
          trigger={(toggle) => (
            <button className="user-card" onClick={toggle}>
              <Avatar name={me.display_name || me.user} picture={me.picture_url} />
              <span className="who">
                <span className="name truncate">{me.display_name}</span>
                <br />
                <span className="role">{all.roles[me.role] ?? me.role_label}</span>
              </span>
              <ChevronsUpDown />
            </button>
          )}
        >
          {(close) => (
            <>
              <MenuItem asChild>
                <Link to="/account" viewTransition onClick={close}>
                  <UserRound /> {t.myAccount}
                </Link>
              </MenuItem>
              {me.account_pictures && (
                <MenuItem
                  onSelect={() => {
                    close();
                    setPicture(true);
                  }}
                >
                  <ImageUp /> {t.changePicture}
                </MenuItem>
              )}
              <VisualEffectsMenu close={close} />
              <MenuSeparator />
              <MenuItem danger onSelect={signOut}>
                <LogOut /> {t.signOut}
              </MenuItem>
            </>
          )}
        </Menu>
        <div className="row" style={{ padding: "0 8px" }}>
          <span className="xsmall faint">Sudoo.sh</span>
          <span className="spacer" />
          <LanguageSwitch signedIn />
          <ThemeButton />
        </div>
      </div>
      {picture && (
        <PictureModal
          person={{ name: me.user, display_name: me.display_name, picture_url: me.picture_url }}
          canChange
          onClose={() => setPicture(false)}
        />
      )}
    </aside>
  );
}

/** Nothing while connected; a small notice only while the connection to the server is lost. */
function Reconnecting({ sync }: { sync: Sync }) {
  const [lost, setLost] = useState(false);
  const t = useT(common).shell;
  useEffect(() => {
    if (sync.state === "open") {
      setLost(false);
      return;
    }
    const timer = setTimeout(() => setLost(true), 3000); // short drops pass unnoticed
    return () => clearTimeout(timer);
  }, [sync.state]);
  if (!lost) return null;
  return (
    <div className="reconnecting" role="status">
      <MarkSpinner />
      {sync.state === "closed" ? t.signedOutReload : t.reconnecting}
    </div>
  );
}

const CRUMBS: Record<string, keyof (typeof common)["en"]["nav"]> = {
  "": "overview",
  projects: "projects",
  "recently-deleted": "projects",
  new: "newInstance",
  settings: "settings",
  "email-templates": "emailTemplates",
  plugins: "plugins",
  accounts: "accounts",
  teams: "teams",
  tokens: "tokens",
  "support-access": "supportAccess",
  servers: "servers",
  backups: "backups",
  activity: "audit",
  github: "github",
  account: "myAccount",
  help: "help",
  products: "products",
  "starter-data": "starterData",
};

// A page's own last crumb, after the page's name (Settings › E-mail): the page sets it, the top bar shows it. The top
// bar stays still while the page changes it (moving between the tabs of Settings).
let subCrumb: string | null = null;
const crumbListeners = new Set<() => void>();
const setSubCrumb = (label: string | null) => {
  subCrumb = label;
  crumbListeners.forEach((listener) => listener());
};
const followSubCrumb = (listener: () => void) => {
  crumbListeners.add(listener);
  return () => crumbListeners.delete(listener);
};

/** Shows `label` after the page's name in the top bar's breadcrumb while the page is open. */
export function useSubCrumb(label: string | null) {
  useEffect(() => {
    setSubCrumb(label);
    return () => setSubCrumb(null);
  }, [label]);
}

// What a page adds to the browser tab's title, before the names the breadcrumb gives (an instance's tab, a branch,
// a part of My account), or in their place (`whole`: the page that says a link leads nowhere).
type TitleParts = { names: readonly string[]; whole: boolean } | null;
let titleParts: TitleParts = null;
const titleListeners = new Set<() => void>();
const followTitleParts = (listener: () => void) => {
  titleListeners.add(listener);
  return () => titleListeners.delete(listener);
};

/** Puts `names` (the most specific first) before the page's own names in the browser tab's title while the page is
 *  open; with `whole`, they are the title's names on their own. Null or empty names add nothing. */
export function usePageTitleParts(names: readonly (string | null | undefined)[] | null, whole = false) {
  const key = JSON.stringify((names ?? []).map((name) => name?.trim()).filter(Boolean));
  useEffect(() => {
    const kept = JSON.parse(key) as string[];
    titleParts = kept.length ? { names: kept, whole } : null;
    titleListeners.forEach((listener) => listener());
    return () => {
      titleParts = null;
      titleListeners.forEach((listener) => listener());
    };
  }, [key, whole]);
}

/** The names of the browser tab's title in the panel's frame, the most specific first (the panel's name follows). */
export function shellTitleNames({
  parts,
  pageName,
  sub,
  own,
  instanceProject,
  projectsName,
}: {
  parts: readonly string[];
  pageName: string | undefined;
  sub: string | null;
  own: TitleParts;
  instanceProject: string | null;
  projectsName: string;
}): (string | undefined)[] {
  if (own?.whole) return [...own.names];
  const extra = own?.names ?? [];
  // an instance: its tab and its name ("Logs · acme-main"), or on its overview its name and its project
  if (parts[0] === "i" && parts[1])
    return extra.length ? [...extra, parts[1]] : [parts[1], instanceProject ?? projectsName];
  return [...extra, ...(pageName && sub ? [sub, pageName] : [pageName])];
}

function Topbar({ onMenu }: { onMenu: () => void }) {
  const location = useLocation();
  const { data: metrics } = useMetrics();
  const parts = location.pathname.split("/").filter(Boolean);
  const server = metrics?.server;
  const all = useT(common);
  const t = all.shell;
  const sub = useSyncExternalStore(followSubCrumb, () => subCrumb);
  const sales = useT(salesWords).nav;
  const maintenance = useT(maintenanceWords).nav;
  const updates = useT(updatesDict).nav;
  const layoutNav = useT(layoutWords).nav;
  const { rules } = useLayout();
  const locale = useLocale();
  // the pages whose names live with their own words, so every page names itself in the top bar
  const others: Record<string, string> = {
    customise: layoutNav,
    maintenance,
    updates,
    orders: sales.orders,
    demos: sales.demos,
    subscriptions: sales.subscriptions,
    suggestions: sales.suggestions,
  };
  const key = CRUMBS[parts[0] ?? ""];
  // a page renamed in the interface layout carries its new name in the top bar and the browser's tab
  const ownName = parts[0] === "recently-deleted" ? undefined : renamed(rules, `menu:/${parts[0] ?? ""}`, locale);
  const pageName = ownName ?? (key ? all.nav[key] : others[parts[0] ?? ""]);
  const { data: instances } = useInstances();
  const { data: projects } = useProjects();
  const reference = parts[0] === "i" ? instances?.find((i) => i.name === parts[1])?.project : null;
  const instanceProject = reference ? (projects?.projects.find((p) => p.id === reference.id) ?? reference) : null;
  const own = useSyncExternalStore(followTitleParts, () => titleParts);
  // the tab's title follows the breadcrumb, the most specific name first
  useDocumentTitle(
    shellTitleNames({
      parts,
      pageName,
      sub,
      own,
      instanceProject: instanceProject?.name ?? null,
      projectsName: all.nav.projects,
    }),
  );
  return (
    <header className="topbar">
      <Button
        className="menu-button"
        variant="ghost"
        icon={<MenuIcon />}
        onClick={onMenu}
        aria-label={all.common.menu}
      />
      <nav className="crumbs" aria-label={t.breadcrumb}>
        {pageName && sub ? (
          <>
            <Link to={parts[0] === "recently-deleted" ? "/projects" : `/${partOfAddress(parts[0])}`} viewTransition>
              {pageName}
            </Link>
            <ChevronRight className="flip-rtl" aria-hidden="true" />
            <span className="current truncate" aria-current="page">
              {sub}
            </span>
          </>
        ) : parts[0] === "i" && parts[1] ? (
          <>
            {/* an instance is inside its project (standalone ones are listed on Projects) */}
            <Link to={instanceProject ? `/projects/${pathPart(instanceProject.id)}` : "/projects"} viewTransition>
              {instanceProject ? <bdi>{instanceProject.name}</bdi> : all.nav.projects}
            </Link>
            <ChevronRight className="flip-rtl" />
            <bdi className="current truncate">{parts[1]}</bdi>
          </>
        ) : (
          <span className="current">{pageName ?? BRAND}</span>
        )}
      </nav>
      <span className="spacer" />
      {server?.cpu_percent != null && (
        <span className="meter hide-sm" title={t.meterTitle}>
          {t.cpu} <b>{percent(server.cpu_percent)}</b> &nbsp; {t.memory} <b>{percent(server.memory_percent)}</b>
        </span>
      )}
      <CustomiseButton />
      <CommandButton />
      <HelpButton />
      <NotificationBell />
    </header>
  );
}

/** Banners about plugins that need attention: a licence ending, in its grace period or ended, changed files. */
function PluginNotices() {
  const can = useCan();
  const { pathname } = useLocation();
  const { data: notices } = usePluginNotices(can("plugins.view"));
  const t = useT(common).shell;
  if (!notices?.length) return null;
  const tone = (level: string) => (level === "danger" ? "danger" : level === "warning" ? "warning" : "info");
  return (
    <div className="notices" role="status">
      {notices.slice(0, 3).map((notice, i) => (
        <Callout key={`${notice.plugin}-${notice.kind}-${i}`} tone={tone(notice.level)}>
          {notice.text}
          {!pathname.startsWith("/plugins") && (
            <>
              {" "}
              <Link to="/plugins/installed" viewTransition>
                {t.openPlugins}
              </Link>
            </>
          )}
        </Callout>
      ))}
    </div>
  );
}

/** Accounts that use the authenticator app without recovery codes (set up before they existed, or all used) are
 *  asked to make them, on every page but the account page where that is done. */
function RecoveryCodesNotice() {
  const me = useMe();
  const { pathname } = useLocation();
  const t = useT(common).shell;
  if (!me.recovery_codes_needed || pathname === "/account") return null;
  return (
    <div className="notices" role="status">
      <Callout tone="warning">
        {t.noRecoveryCodes}{" "}
        <Link to="/account" viewTransition>
          {t.makeRecoveryCodes}
        </Link>
      </Callout>
    </div>
  );
}

/** The frame of every signed-in page: sidebar, top bar, live updates. */
export function Shell() {
  const can = useCan();
  return (
    <LayoutProvider canEdit={can("ui.customise")}>
      <ShellFrame />
    </LayoutProvider>
  );
}

function ShellFrame() {
  const sync = useLiveEvents(true);
  const [menuOpen, setMenuOpen] = useState(false);
  const narrow = useMedia(NARROW);
  const rtl = useDirection() === "rtl";
  const menuLabel = useT(common).common.menu;
  const { pathname } = useLocation();
  useEffect(() => setMenuOpen(false), [pathname, narrow]);
  return (
    <div className="shell">
      <PageMotion />
      <PanelColours />
      {narrow ? (
        // up to 960px the sidebar is a sheet from the inline-start edge, opened from the top bar
        <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
          <SheetContent
            side={rtl ? "right" : "left"}
            showCloseButton={false}
            className="sidebar-sheet"
            aria-describedby={undefined}
          >
            <SheetTitle className="sr-only">{menuLabel}</SheetTitle>
            <Sidebar />
          </SheetContent>
        </Sheet>
      ) : (
        <Sidebar />
      )}
      <div className="main">
        <Topbar onMenu={() => setMenuOpen(true)} />
        <Reconnecting sync={sync} />
        <PanelProblems />
        <PluginNotices />
        <RecoveryCodesNotice />
        {/* no placeholder while it loads: the banner is usually empty, and a bar that shows and goes is noise */}
        <PremiumSlot name="shell.banner" loading={null} />
        <PlanBanner />
        {pathname !== "/maintenance" && <MaintenanceBanner />}
        <Outlet />
        <VisualEffects />
      </div>
      <BackToTop />
      <CommandPalette />
      <Tour />
      <Notifier />
    </div>
  );
}

/** True inside another page: a project's branch shows its instance's page in its own pane, where Page draws a plain
 *  block instead of a second <main>. */
export const InsidePage = createContext(false);

export function Page({ children, wide }: { children: ReactNode; wide?: boolean }) {
  const inside = useContext(InsidePage);
  if (inside) return <div className="page-inside">{children}</div>;
  return (
    <main className="page" tabIndex={-1} style={wide ? { maxWidth: 1600 } : undefined}>
      {children}
    </main>
  );
}

/** Something shown next to the titles of the pages inside it (a premium page's plans, in the demo). */
export const PageMark = createContext<ReactNode>(null);

/** A page's title, its line under it and its actions. `below` goes under the titles and `side` under the actions,
 *  which then sit at the top (a project's chosen branch and its commands). */
export function PageHead({
  title,
  children,
  actions,
  below,
  side,
  tour,
}: {
  title: ReactNode;
  children?: ReactNode;
  actions?: ReactNode;
  below?: ReactNode;
  side?: ReactNode;
  /** This page's tour: a "?" button in the header starts it, and it starts by itself on a first visit. */
  tour?: TourDef;
}) {
  const mark = useContext(PageMark);
  const me = useMe();
  const words = useT(tourWords);
  const tourButton = tour && me.tours.enabled && (
    <Button
      variant="ghost"
      size="sm"
      icon={<CircleHelp />}
      aria-label={words.takeTour}
      title={words.takeTour}
      onClick={() => askTour(tour.id)}
    />
  );
  const shownActions =
    tourButton || actions ? (
      <>
        {tourButton}
        {actions}
      </>
    ) : null;
  return (
    <div className={side ? "page-head page-head-split" : "page-head"}>
      <div className="titles">
        {mark ? (
          <div className="row-wrap" style={{ gap: 12 }}>
            <h1>
              <PageTitle>{title}</PageTitle>
            </h1>
            {mark}
          </div>
        ) : (
          <h1>
            <PageTitle>{title}</PageTitle>
          </h1>
        )}
        {children && <p>{children}</p>}
        {below}
      </div>
      {side ? (
        <div className="page-head-side">
          {shownActions && <div className="actions">{shownActions}</div>}
          {side}
        </div>
      ) : (
        shownActions && <div className="actions">{shownActions}</div>
      )}
      {tour && <Tour def={tour} />}
    </div>
  );
}
