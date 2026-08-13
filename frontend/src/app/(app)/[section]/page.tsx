"use client";

import { useParams } from "next/navigation";

import { NAV_ITEMS } from "@/lib/navigation";

/**
 * Empty-state placeholder for navigation sections that ship in later phases
 * (Employee, Tasks, Approvals, Content, Campaigns, Leads, Analytics,
 * Knowledge, Integrations, Settings).
 */
export default function PlaceholderPage() {
  const params = useParams<{ section: string }>();
  const item = NAV_ITEMS.find((n) => n.slug === params.section);
  const title = item?.label ?? params.section;
  const isUpcoming =
    item !== undefined && item.slug !== "home";

  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-2 px-6">
      <h1 className="text-section font-semibold tracking-tight">{title}</h1>
      {isUpcoming ? (
        <p className="max-w-md text-center text-body leading-6 text-secondary">
          This area ships in a later phase. Your AI employee will work through it
          automatically once enabled.
        </p>
      ) : (
        <p className="text-body text-secondary">Nothing here yet.</p>
      )}
    </div>
  );
}