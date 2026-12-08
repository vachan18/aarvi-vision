import {
  ChartBarIcon,
  ClockCounterClockwiseIcon,
  CpuIcon,
  HouseIcon,
  type Icon,
  PersonArmsSpreadIcon,
  UserFocusIcon,
  UserPlusIcon,
  UsersThreeIcon,
} from '@phosphor-icons/react';

export interface NavItem {
  /** Path inside the React app (router basename is /app). */
  path: string;
  label: string;
  /** Document title and page heading. */
  title: string;
  icon: Icon;
  group: 'Workspace' | 'Insights' | 'Settings';
  /** The classic (Jinja) page that still provides this feature until it is migrated. */
  classicHref: string;
  /** Epic #138 phase that migrates the page. */
  phase: string;
  summary: string;
}

/** Same groups, order and labels as the classic sidebar (app/templates/base.html). */
export const NAV_ITEMS: readonly NavItem[] = [
  {
    path: '/',
    label: 'Dashboard',
    title: 'Dashboard',
    icon: HouseIcon,
    group: 'Workspace',
    classicHref: '/',
    phase: 'O4 (#143)',
    summary: 'Today at a glance: recognitions, people and system health.',
  },
  {
    path: '/live',
    label: 'Live Vision',
    title: 'Live Vision',
    icon: UserFocusIcon,
    group: 'Workspace',
    classicHref: '/live',
    phase: 'O2 (#141)',
    summary: 'Camera, face recognition and spoken announcements.',
  },
  {
    path: '/register',
    label: 'Register person',
    title: 'Register a person',
    icon: UserPlusIcon,
    group: 'Workspace',
    classicHref: '/register',
    phase: 'O3 (#142)',
    summary: 'Add someone with their consent and a few reference photos.',
  },
  {
    path: '/manage',
    label: 'Manage people',
    title: 'Manage people',
    icon: UsersThreeIcon,
    group: 'Workspace',
    classicHref: '/manage',
    phase: 'O3 (#142)',
    summary: 'Search, rename, update photos, back up or remove profiles.',
  },
  {
    path: '/history',
    label: 'Recognition history',
    title: 'Recognition history',
    icon: ClockCounterClockwiseIcon,
    group: 'Insights',
    classicHref: '/history',
    phase: 'O4 (#143)',
    summary: 'Every recorded sighting, with filters and export.',
  },
  {
    path: '/analytics',
    label: 'Analytics',
    title: 'Analytics',
    icon: ChartBarIcon,
    group: 'Insights',
    classicHref: '/analytics',
    phase: 'O4 (#143)',
    summary: 'Trends, expression estimates, processing speed and presence.',
  },
  {
    path: '/accessibility',
    label: 'Voice & accessibility',
    title: 'Voice & accessibility',
    icon: PersonArmsSpreadIcon,
    group: 'Settings',
    classicHref: '/accessibility',
    phase: 'O4 (#143)',
    summary: 'Voice, sound, text size, contrast, motion and theme.',
  },
  {
    path: '/diagnostics',
    label: 'System health',
    title: 'System health',
    icon: CpuIcon,
    group: 'Settings',
    classicHref: '/diagnostics',
    phase: 'O4 (#143)',
    summary: 'Models, storage, benchmark and maintenance.',
  },
];

export const NAV_GROUPS = ['Workspace', 'Insights', 'Settings'] as const;

export function findNavItem(pathname: string): NavItem | undefined {
  const normalised = pathname.replace(/\/+$/, '') || '/';
  return NAV_ITEMS.find((item) => item.path === normalised);
}

/** Pages that are not in the sidebar; each belongs to a sidebar item, which is shown as current. */
const CHILD_PAGES: readonly { pattern: RegExp; parent: string; title: string }[] = [
  { pattern: /^\/person\/\d+$/, parent: '/manage', title: 'Person profile' },
];

/** The page for a path: a sidebar item, or a child page with its parent item. */
export function findPage(pathname: string): { item: NavItem; title: string } | undefined {
  const item = findNavItem(pathname);
  if (item) return { item, title: item.title };
  const normalised = pathname.replace(/\/+$/, '');
  const child = CHILD_PAGES.find((page) => page.pattern.test(normalised));
  const parent = child && NAV_ITEMS.find((candidate) => candidate.path === child.parent);
  return child && parent ? { item: parent, title: child.title } : undefined;
}
