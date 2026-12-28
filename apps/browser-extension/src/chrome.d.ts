export {};

declare global {
  namespace chrome {
    namespace storage {
      interface StorageArea {
        get(keys?: string | string[] | Record<string, unknown> | null): Promise<Record<string, unknown>>;
        set(items: Record<string, unknown>): Promise<void>;
        remove(keys: string | string[]): Promise<void>;
      }
      const local: StorageArea;
    }

    namespace runtime {
      interface MessageSender {
        tab?: { id?: number; url?: string; title?: string };
      }
      function sendMessage(message: unknown): Promise<unknown>;
      function openOptionsPage(): Promise<void>;
      function getURL(path: string): string;
      const onMessage: {
        addListener(
          listener: (
            message: unknown,
            sender: MessageSender,
            sendResponse: (response: unknown) => void,
          ) => boolean | void,
        ): void;
      };
      const onInstalled: {
        addListener(listener: () => void): void;
      };
    }

    namespace tabs {
      interface Tab {
        id?: number;
        url?: string;
        title?: string;
        active?: boolean;
      }
      function query(queryInfo: { active?: boolean; currentWindow?: boolean }): Promise<Tab[]>;
      function sendMessage(tabId: number, message: unknown): Promise<unknown>;
    }

    namespace cookies {
      interface Cookie {
        name: string;
        value: string;
      }
      function get(details: { url: string; name: string }): Promise<Cookie | null>;
    }

    namespace permissions {
      function request(permissions: { origins?: string[] }): Promise<boolean>;
      function contains(permissions: { origins?: string[] }): Promise<boolean>;
    }

    namespace contextMenus {
      interface OnClickData {
        menuItemId: string;
        selectionText?: string;
      }
      interface CreateProperties {
        id: string;
        title: string;
        contexts: string[];
      }
      function create(properties: CreateProperties): void;
      function removeAll(): Promise<void>;
      const onClicked: {
        addListener(
          listener: (info: OnClickData, tab: tabs.Tab) => void,
        ): void;
      };
    }

    namespace action {
      function setBadgeText(details: { text: string; tabId?: number }): Promise<void>;
      function setBadgeBackgroundColor(details: { color: string; tabId?: number }): Promise<void>;
    }
  }
}
