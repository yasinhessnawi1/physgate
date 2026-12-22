/**
 * Every screen the app has: the navigation group it is listed in, its address, its title and
 * icon, and whether it opens the shell's inspector. The shell renders the navigation from this
 * list and never imports a screen itself, so a later screen is one folder and one line here.
 */
import { type ComponentType, lazy } from "react";
// The thesis-only views arrive through the build's slot, never by an import of their folder.
import { THESIS_VIEWS } from "virtual:physgate-thesis-views";

import type { IconName } from "../design/components/icons/Icon";
import type { AreaId } from "../shell/areas";
import type { GroupId } from "../shell/groups";
import type { ViewProps } from "../shell/header";

/** The run chooser the shell draws at the top of its navigation, for every screen. */
export { RunChooser } from "./common/RunSwitcher";

export interface ViewDef {
  /** The navigation group it is listed under. */
  readonly group: GroupId;
  /** The first segment of its address, as today's addresses have it. */
  readonly area: AreaId;
  readonly slug: string;
  readonly title: string;
  readonly icon: IconName;
  readonly component: ComponentType<ViewProps>;
  /** It shows its selection in the shell's inspector region. */
  readonly inspector?: boolean;
  /**
   * It shows one run, the one the navigation's chooser names: the chooser reads the runs on it.
   * On any other screen the chooser reads nothing until it is opened.
   */
  readonly run?: boolean;
}

export const VIEWS: readonly ViewDef[] = [
  {
    group: "home",
    area: "home",
    slug: "overview",
    run: true,
    title: "Home",
    icon: "layout-dashboard",
    component: lazy(() => import("./home/Home")),
  },
  {
    group: "home",
    area: "collaboration",
    slug: "approval-queue",
    run: true,
    title: "Queue",
    icon: "inbox",
    component: lazy(() => import("./queue/Queue")),
  },
  {
    group: "run",
    area: "orchestration",
    slug: "run-timeline",
    run: true,
    title: "Run timeline",
    icon: "activity",
    component: lazy(() => import("./run-timeline/RunTimeline")),
    inspector: true,
  },
  {
    group: "run",
    area: "orchestration",
    slug: "design-graph",
    run: true,
    title: "Design graph",
    icon: "network",
    component: lazy(() => import("./design-graph/DesignGraph")),
    inspector: true,
  },
  {
    group: "run",
    area: "orchestration",
    slug: "gate-checks",
    run: true,
    title: "Gate checks",
    icon: "shield-check",
    component: lazy(() => import("./gate-checks/GateChecks")),
  },
  {
    group: "run",
    area: "orchestration",
    slug: "design-files",
    run: true,
    title: "Design files",
    icon: "package",
    component: lazy(() => import("./design-files/DesignScreen")),
  },
  {
    group: "run",
    area: "home",
    slug: "run-records",
    run: true,
    title: "Run records",
    icon: "file-text",
    component: lazy(() => import("./run-records/RunRecords")),
  },
  {
    group: "run",
    area: "orchestration",
    slug: "drawings",
    run: true,
    title: "Drawings",
    icon: "pencil",
    component: lazy(() => import("./drawings/Drawings")),
  },
  {
    group: "reference",
    area: "reference",
    slug: "library",
    title: "Library",
    icon: "library",
    component: lazy(() => import("./library/Library")),
    inspector: true,
  },
  {
    group: "reference",
    area: "reference",
    slug: "glossary",
    title: "Glossary",
    icon: "book-open",
    component: lazy(() => import("./glossary/Glossary")),
  },
  {
    group: "analyse",
    area: "simulation",
    slug: "series",
    run: true,
    title: "Simulation",
    icon: "chart-line",
    component: lazy(() => import("./simulation/Simulation")),
  },
  // The thesis-only views, from the build's slot: none when the build has no thesis folder. The
  // slot's list is the thesis folder's, typed there as views of this registry.
  ...(THESIS_VIEWS as readonly ViewDef[]),
  // Concept alternatives, shown side by side and never measured: read-only, at the address
  // area kept for the concept stage; listed last under Analyse, after the slot's views.
  {
    group: "analyse",
    area: "concept",
    slug: "alternatives",
    title: "Concepts",
    icon: "git-compare-arrows",
    component: lazy(() => import("./concepts/Concepts")),
  },
  // How this app is set up, at the navigation's foot.
  {
    group: "settings",
    area: "home",
    slug: "settings",
    run: true,
    title: "Settings",
    icon: "settings",
    component: lazy(() => import("./settings/Settings")),
  },
];
