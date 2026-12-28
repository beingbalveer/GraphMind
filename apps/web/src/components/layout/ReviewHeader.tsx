"use client";

import React from "react";
import { RotateCcw } from "lucide-react";
import { IconButton } from "@/components/ui/icon-button";
import { SidebarToggleIcon } from "@/components/ui/sidebar-toggle-icon";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

export interface ReviewHeaderProps {
  dueToday?: number;
  overdue?: number;
  isSidebarOpen?: boolean;
  onToggleSidebar?: () => void;
  className?: string;
}

/**
 * ReviewHeader — Dedicated 52px top bar for the daily FSRS review queue.
 */
export function ReviewHeader({
  dueToday,
  overdue,
  isSidebarOpen = true,
  onToggleSidebar,
  className,
}: ReviewHeaderProps) {
  return (
    <header
      data-testid="review-header"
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

        <div className="flex items-center gap-2 min-w-0 text-sm">
          <div className="flex items-center gap-1.5 font-medium text-foreground min-w-0">
            <RotateCcw className="size-4 text-primary shrink-0" />
            <span className="truncate">Review Today</span>
          </div>
          {typeof dueToday === "number" && (
            <Badge variant="secondary" className="hidden sm:inline-flex shrink-0">
              {dueToday} due
            </Badge>
          )}
          {typeof overdue === "number" && overdue > 0 && (
            <Badge variant="warning" className="hidden sm:inline-flex shrink-0">
              {overdue} overdue
            </Badge>
          )}
        </div>
      </div>
    </header>
  );
}
