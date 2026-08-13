/**
 * Primary navigation (D-NAV): Home, Employee, Tasks, Approvals, Content,
 * Campaigns, Leads, Analytics, Knowledge, Integrations, Settings.
 */
export interface NavItem {
  slug: string;
  label: string;
  href: string;
}

export const NAV_ITEMS: NavItem[] = [
  { slug: "home", label: "Home", href: "/home" },
  { slug: "employee", label: "Employee", href: "/employee" },
  { slug: "tasks", label: "Tasks", href: "/tasks" },
  { slug: "approvals", label: "Approvals", href: "/approvals" },
  { slug: "content", label: "Content", href: "/content" },
  { slug: "campaigns", label: "Campaigns", href: "/campaigns" },
  { slug: "leads", label: "Leads", href: "/leads" },
  { slug: "analytics", label: "Analytics", href: "/analytics" },
  { slug: "knowledge", label: "Knowledge", href: "/knowledge" },
  { slug: "integrations", label: "Integrations", href: "/integrations" },
  { slug: "settings", label: "Settings", href: "/settings" },
];