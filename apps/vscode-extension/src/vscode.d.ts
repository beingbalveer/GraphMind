declare module "vscode" {
  type Thenable<T> = PromiseLike<T>;

  export interface Disposable {
    dispose(): void;
  }

  export interface Uri {
    fsPath: string;
    path: string;
    scheme: string;
    toString(): string;
  }

  export interface Position {
    line: number;
    character: number;
  }

  export interface Range {
    start: Position;
    end: Position;
  }

  export type Selection = Range;

  export interface TextDocument {
    uri: Uri;
    fileName: string;
    languageId: string;
    getText(range?: Range): string;
  }

  export interface TextEditor {
    document: TextDocument;
    selection: Selection;
  }

  export interface WorkspaceConfiguration {
    get<T>(section: string, defaultValue: T): T;
  }

  export interface StatusBarItem {
    text: string;
    tooltip?: string;
    command?: string;
    show(): void;
    hide(): void;
    dispose(): void;
  }

  export interface Progress<T> {
    report(value: T): void;
  }

  export interface OutputChannel {
    appendLine(value: string): void;
    show(preserveFocus?: boolean): void;
    dispose(): void;
  }

  export interface ExtensionContext {
    subscriptions: Disposable[];
    secrets: {
      get(key: string): Thenable<string | undefined>;
      store(key: string, value: string): Thenable<void>;
      delete(key: string): Thenable<boolean>;
    };
  }

  export enum ProgressLocation {
    Notification = 15,
  }

  export enum StatusBarAlignment {
    Left = 1,
    Right = 2,
  }

  export const window: {
    activeTextEditor: TextEditor | undefined;
    showInformationMessage(message: string, ...items: string[]): Thenable<string | undefined>;
    showWarningMessage(message: string, ...items: string[]): Thenable<string | undefined>;
    showErrorMessage(message: string, ...items: string[]): Thenable<string | undefined>;
    showInputBox(options?: {
      prompt?: string;
      placeHolder?: string;
      password?: boolean;
      ignoreFocusOut?: boolean;
      validateInput?: (value: string) => string | undefined | Thenable<string | undefined>;
    }): Thenable<string | undefined>;
    createStatusBarItem(alignment?: StatusBarAlignment, priority?: number): StatusBarItem;
    withProgress<R>(
      options: { location: ProgressLocation; title?: string; cancellable?: boolean },
      task: (progress: Progress<{ message?: string }>, token: unknown) => Thenable<R>,
    ): Thenable<R>;
    createOutputChannel(name: string): OutputChannel;
  };

  export const workspace: {
    getConfiguration(section?: string): WorkspaceConfiguration;
    asRelativePath(pathOrUri: Uri | string): string;
  };

  export const env: {
    openExternal(target: Uri): Thenable<boolean>;
  };

  export const commands: {
    registerCommand(command: string, callback: (...args: unknown[]) => unknown): Disposable;
    executeCommand<T = unknown>(command: string, ...args: unknown[]): Thenable<T>;
  };

  export const Uri: {
    parse(value: string): Uri;
    file(path: string): Uri;
  };
}
