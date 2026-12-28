"use client";

import React from "react";
import { ArrowLeft, BarChart3 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { SidebarToggleIcon } from "@/components/ui/sidebar-toggle-icon";
import { cn } from "@/lib/utils";

export interface StatsHeaderProps {
  isSidebarOpen?: boolean;
  onToggleSidebar?: () => void;
  onBack?: () => void;
  backLabel?: string;
  className?: string;
}

/**
 * StatsHeader — Dedicated 52px top bar for the Learning Stats view.
 */
export function StatsHeader({
  isSidebarOpen = true,
  onToggleSidebar,
  onBack,
  backLabel = "Back to chat",
  className,
}: StatsHeaderProps) {
  return (
    <header
      data-testid="stats-header"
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
          <BarChart3 className="size-4 text-primary shrink-0" aria-hidden="true" />
          <span className="truncate">Learning Stats</span>
        </div>
      </div>

      {onBack && (
        <Button variant="ghost" size="sm" onClick={onBack}>
          <ArrowLeft className="size-3.5" aria-hidden="true" />
          {backLabel}
        </Button>
      )}
    </header>
  );
}
