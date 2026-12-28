"use client";

import React from "react";
import { CalendarClock } from "lucide-react";
import { IconButton } from "@/components/ui/icon-button";
import { SidebarToggleIcon } from "@/components/ui/sidebar-toggle-icon";
import { cn } from "@/lib/utils";

export interface PlannerHeaderProps {
  isSidebarOpen?: boolean;
  onToggleSidebar?: () => void;
  className?: string;
}

/**
 * PlannerHeader — Dedicated 52px top bar for the Study Session Planner view.
 */
export function PlannerHeader({
  isSidebarOpen = true,
  onToggleSidebar,
  className,
}: PlannerHeaderProps) {
  return (
    <header
      data-testid="planner-header"
      className={cn(
        "h-13 bg-background text-foreground px-3 sm:px-4 flex items-center justify-between z-30 shrink-0 select-none border-b border-border",
        className
      )}
    >
      <div className="flex items-center gap-2 sm:gap-3 min-w-0 flex-1 mr-2 sm:mr-4">
        {onToggleSidebar && (
          <IconButton
            label={isSidebarOpen ? "Close navigation" : "Open navigation"}
            aria-expanded={isSidebarOpen}
            onClick={onToggleSidebar}
            className="md:hidden shrink-0"
          >
            <SidebarToggleIcon className="size-5" />
          </IconButton>
        )}

        <div className="flex items-center gap-1.5 font-medium text-foreground text-sm min-w-0">
          <CalendarClock className="size-4 text-primary shrink-0" />
          <span className="truncate">Study Planner</span>
        </div>
      </div>
    </header>
  );
}
