import { useEffect, type RefObject } from "react";
import { getCurrentWindow, LogicalSize } from "@tauri-apps/api/window";

import type { AppView } from "../types";

export const ISLAND_COLLAPSED = { width: 280, height: 46 };
export const ISLAND_EXPANDED_SESSION = { width: 420, height: 580 };
export const ISLAND_EXPANDED_PROFILE = { width: 560, height: 640 };

export type IslandLayout = {
  expanded: boolean;
  view?: AppView;
  compactMode?: boolean;
  transcriptOpen?: boolean;
  responseOpen?: boolean;
};

function sessionSize(layout: IslandLayout) {
  const width = ISLAND_EXPANDED_SESSION.width;
  const transcriptOpen = layout.transcriptOpen !== false;
  const responseOpen = layout.responseOpen !== false;
  const compact = Boolean(layout.compactMode);

  const chrome =
    52 + // island
    (compact ? 0 : 36) + // tabs
    64 + // two panel headers
    (compact ? 0 : 118); // controls

  if (!transcriptOpen && !responseOpen) {
    return { width, height: chrome };
  }
  if (transcriptOpen && !responseOpen) {
    return { width, height: chrome + 168 };
  }
  if (!transcriptOpen && responseOpen) {
    return { width, height: chrome + 220 };
  }
  return {
    width,
    height: compact ? 500 : ISLAND_EXPANDED_SESSION.height,
  };
}

export function useIslandWindow(
  layout: IslandLayout,
  appRef?: RefObject<HTMLElement | null>,
) {
  const expanded = layout.expanded;
  const view = layout.view ?? "session";
  const compactMode = Boolean(layout.compactMode);
  const transcriptOpen = layout.transcriptOpen !== false;
  const responseOpen = layout.responseOpen !== false;
  const fitToContent =
    expanded && view === "session" && (!transcriptOpen || !responseOpen);

  useEffect(() => {
    let cancelled = false;
    const sync = async () => {
      try {
        const win = getCurrentWindow();
        if (!expanded) {
          await win.setSize(new LogicalSize(ISLAND_COLLAPSED.width, ISLAND_COLLAPSED.height));
          return;
        }
        if (view === "profile") {
          await win.setSize(
            new LogicalSize(ISLAND_EXPANDED_PROFILE.width, ISLAND_EXPANDED_PROFILE.height),
          );
          return;
        }
        if (fitToContent) {
          await new Promise<void>((resolve) => {
            requestAnimationFrame(() => resolve());
          });
          const measured = appRef?.current?.getBoundingClientRect().height;
          const fallback = sessionSize({
            expanded,
            view,
            compactMode,
            transcriptOpen,
            responseOpen,
          });
          const height = Math.max(120, Math.ceil(measured || fallback.height));
          if (!cancelled) {
            await win.setSize(new LogicalSize(fallback.width, height));
          }
          return;
        }
        const size = sessionSize({
          expanded,
          view,
          compactMode,
          transcriptOpen,
          responseOpen,
        });
        await win.setSize(new LogicalSize(size.width, size.height));
      } catch {
        // not in Tauri shell
      }
    };
    sync();
    return () => {
      cancelled = true;
    };
  }, [expanded, view, compactMode, transcriptOpen, responseOpen, fitToContent, appRef]);
}

export async function startWindowDrag(e: React.MouseEvent) {
  if (e.button !== 0) return;
  if ((e.target as HTMLElement).closest("button")) return;
  try {
    await getCurrentWindow().startDragging();
  } catch {
    // ignore
  }
}
