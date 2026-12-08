import {
  ChartBarIcon,
  ClockCounterClockwiseIcon,
  CpuIcon,
  HouseIcon,
  LockKeyIcon,
  PersonArmsSpreadIcon,
  ScanIcon,
  SlidersHorizontalIcon,
  UserFocusIcon,
  UserPlusIcon,
  UsersThreeIcon,
  type Icon,
} from '@phosphor-icons/react';

/**
 * Signature navigation (#191): four noun tabs for Care, plus Who's here, which has its own
 * minimal screen. Every classic URL keeps working; each one belongs to a tab.
 */
export type TabId = 'home' | 'people' | 'activity' | 'settings';

export interface Tab {
  id: TabId;
  label: string;
  /** Where the tab goes. */
  path: string;
  icon: Icon;
}

export const TABS: readonly Tab[] = [
  { id: 'home', label: 'Home', path: '/', icon: HouseIcon },
  { id: 'people', label: 'People', path: '/manage', icon: UsersThreeIcon },
  { id: 'activity', label: 'Activity', path: '/history', icon: ClockCounterClockwiseIcon },
  { id: 'settings', label: 'Settings', path: '/accessibility', icon: SlidersHorizontalIcon },
];

export interface PageInfo {
  /** Path inside the React app (router basename is /app). */
  path: string;
  /** Document title and page heading. */
  title: string;
  /** The tab shown as current; Who's here has none. */
  tab: TabId | null;
  icon: Icon;
  /** Shown in search results. */
  summary: string;
  /** Extra words that find this page in search. */
  keywords?: string;
}

export const PAGES: readonly PageInfo[] = [
  {
    path: '/',
    title: 'Home',
    tab: 'home',
    icon: HouseIcon,
    summary: 'Who came by today and what needs you.',
    keywords: 'dashboard today',
  },
  {
    path: '/live',
    title: "Who's here",
    tab: null,
    icon: ScanIcon,
    summary: 'Point the camera and hear who is there.',
    keywords: 'live vision camera recognise',
  },
  {
    path: '/manage',
    title: 'People',
    tab: 'people',
    icon: UsersThreeIcon,
    summary: 'Everyone AARVI can recognise.',
    keywords: 'manage directory backup restore',
  },
  {
    path: '/register',
    title: 'Introduce someone',
    tab: 'people',
    icon: UserPlusIcon,
    summary: 'Add someone, with their consent and a few photos.',
    keywords: 'register add person enrol',
  },
  {
    path: '/history',
    title: 'History',
    tab: 'activity',
    icon: ClockCounterClockwiseIcon,
    summary: 'Every sighting, with filters and export.',
    keywords: 'activity log sightings',
  },
  {
    path: '/analytics',
    title: 'Insights',
    tab: 'activity',
    icon: ChartBarIcon,
    summary: 'Who came by most, when, and how AARVI is doing.',
    keywords: 'analytics charts trends',
  },
  {
    path: '/accessibility',
    title: 'Comfort',
    tab: 'settings',
    icon: PersonArmsSpreadIcon,
    summary: 'Text size, theme, contrast, motion, voice and sounds.',
    keywords: 'accessibility voice speech theme text size contrast',
  },
  {
    path: '/privacy',
    title: 'Privacy & data',
    tab: 'settings',
    icon: LockKeyIcon,
    summary: 'Backup, restore, history retention and the carer passcode.',
    keywords: 'backup restore export import retention passcode',
  },
  {
    path: '/diagnostics',
    title: 'System',
    tab: 'settings',
    icon: CpuIcon,
    summary: 'Health of the models and database, and maintenance.',
    keywords: 'diagnostics health benchmark maintenance',
  },
];

/** Sub-pages shown as a row of tabs under a section's heading. */
export const SECTION_PAGES: Partial<Record<TabId, readonly string[]>> = {
  activity: ['/history', '/analytics'],
  settings: ['/accessibility', '/privacy', '/diagnostics'],
};

/** Pages without their own entry above; each belongs to a tab. */
const CHILD_PAGES: readonly { pattern: RegExp; title: string; tab: TabId; icon: Icon }[] = [
  { pattern: /^\/person\/\d+$/, title: 'Person', tab: 'people', icon: UserFocusIcon },
];

export function normalisePath(pathname: string): string {
  return pathname.replace(/\/+$/, '') || '/';
}

export function findPage(pathname: string): PageInfo | undefined {
  const path = normalisePath(pathname);
  const page = PAGES.find((candidate) => candidate.path === path);
  if (page) return page;
  const child = CHILD_PAGES.find((candidate) => candidate.pattern.test(path));
  return child && { path, title: child.title, tab: child.tab, icon: child.icon, summary: '' };
}

export function pageByPath(path: string): PageInfo {
  const page = PAGES.find((candidate) => candidate.path === path);
  if (!page) throw new Error(`Unknown page ${path}`);
  return page;
}
