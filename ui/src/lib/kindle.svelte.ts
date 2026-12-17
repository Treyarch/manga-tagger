import { getJson, postJson } from "./api";
import { pushToast } from "./toast";

export type Book = {
  id: string;
  file: string;
  title: string;
  series: string;
  number: string;
  size: number;
  cover: string;
  managed: boolean;
  local: string;
  updated: boolean;
};
type Entry = {
  path: string;
  title: string;
  target: string;
  direction: string;
  previous: Book | null;
  skip: string;
};
type Plan = { device: string; profile: string; token: string; entries: Entry[] };
type Transfer = Entry & { state: string; detail: string; progress: number };
type Status = {
  device: string;
  devices: { id: string; profile: string }[];
  free: number;
  profile: string;
  books: Book[];
  error: string;
  queue: Transfer[];
  busy: boolean;
  queueDevice: string;
};

export function fileSize(bytes: number) {
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1024 ** 2) return Math.ceil(bytes / 1024) + " KB";
  if (bytes < 1024 ** 3) return (bytes / 1024 ** 2).toFixed(1) + " MB";
  return (bytes / 1024 ** 3).toFixed(1) + " GB";
}

export function decision(entry: Entry, replace: boolean) {
  if (entry.skip) return entry.skip;
  if (!entry.previous) return "Send";
  if (!replace) return "Already on Kindle";
  return entry.previous.updated ? "Update" : "Replace";
}

export function retryable(state: string) {
  return ["Paused", "Cancelled", "Failed", "Interrupted"].includes(state);
}

function refreshSummary(before: Status, after: Status) {
  if (before.device !== after.device) return "Kindle connected";
  const oldFiles = new Set(before.books.map((book) => book.file));
  const newFiles = new Set(after.books.map((book) => book.file));
  const added = [...newFiles].filter((file) => !oldFiles.has(file)).length;
  const removed = [...oldFiles].filter((file) => !newFiles.has(file)).length;
  const changes = [added && added + " added", removed && removed + " removed"]
    .filter(Boolean)
    .join(", ");
  return "Kindle refreshed · " + (changes || "Book list unchanged");
}

export class KindleClient {
  state = $state<Status>({
    device: "",
    devices: [],
    free: 0,
    profile: "",
    books: [],
    error: "",
    queue: [],
    busy: false,
    queueDevice: "",
  });
  mode = $state(false);
  modal = $state<"" | "draft" | "send" | "remove" | "queue" | "close" | "eject">("");
  plan = $state<Plan | null>(null);
  paths = $state<string[]>([]);
  removal = $state<Book[]>([]);
  target = "";
  replace = $state(false);
  direction = $state("auto");
  filter = $state("all");
  pending = $state(false);
  refreshing = $state(false);
  private polling = false;
  private generation = 0;
  after = $state<"" | "eject" | "close">("");
  active = $derived(this.state.queue.find((i) => ["Converting", "Transferring"].includes(i.state)));
  copies = $derived(
    new Map(
      this.state.device ? this.state.books.filter((b) => b.local).map((b) => [b.local, b]) : [],
    ),
  );
  connected = $derived(!!this.state.device);
  connectionLabel = $derived.by(() => {
    if (this.state.error) return "Connection error";
    if (this.connected) return "Connected";
    if (this.state.devices.length > 1) return "Choose a Kindle";
    return "Disconnected";
  });
  canSend = $derived(this.connected && !this.state.busy && !this.pending && !this.after);
  eligible = $derived(
    this.plan?.entries.filter((e) => !e.skip && (!e.previous || this.replace)).length ?? 0,
  );

  async poll() {
    if (this.polling || this.pending) return;
    this.polling = true;
    const generation = this.generation;
    try {
      const result = await getJson<Status>("/api/kindle");
      if (generation !== this.generation) return;
      this.state = result;
      if (this.after && !result.busy) {
        const action = this.after;
        this.after = "";
        await this.finish(action);
      }
    } catch (error) {
      if (generation !== this.generation) return;
      this.state.error = String(error);
      this.state.device = "";
    } finally {
      this.polling = false;
    }
  }

  private async request(fn: () => Promise<void>) {
    if (this.pending) return;
    this.pending = true;
    this.generation++;
    try {
      await fn();
    } catch (error) {
      pushToast(error instanceof Error ? error.message : String(error), "error");
    } finally {
      this.pending = false;
      void this.poll();
    }
  }

  connect(device: string) {
    return this.request(async () => {
      this.refreshing = true;
      try {
        const before = this.state;
        const result = await postJson<Status>("/api/kindle/connect", { device });
        this.state = result;
        if (result.error) {
          pushToast(result.error, "error");
        } else if (!result.device) {
          pushToast(
            result.devices.length > 1
              ? "Choose a Kindle to refresh."
              : "Kindle disconnected. Showing the saved library.",
            "error",
          );
        } else {
          pushToast(refreshSummary(before, result), "ok", "refreshCw");
        }
      } finally {
        this.refreshing = false;
      }
    });
  }

  preview(paths: string[]) {
    this.modal = "";
    return this.request(async () => {
      this.plan = await postJson<Plan>("/api/kindle/preview", { device: this.state.device, paths });
      this.direction = "auto";
      this.replace = false;
      this.modal = "send";
    });
  }

  send() {
    return this.request(async () => {
      await postJson("/api/kindle/send", {
        device: this.plan!.device,
        token: this.plan!.token,
        direction: this.direction,
        replace: this.replace,
      });
      this.modal = "";
    });
  }

  confirmRemove(books: Book[]) {
    this.target = this.state.device;
    this.removal = books;
    this.modal = "remove";
  }

  remove() {
    return this.request(async () => {
      await postJson("/api/kindle/remove", {
        device: this.target,
        ids: this.removal.map((b) => b.id),
      });
      this.modal = "";
    });
  }

  control(action: "retry" | "cancel", path?: string) {
    return this.request(async () => {
      await postJson("/api/kindle/" + action, { device: this.state.queueDevice, path });
    });
  }

  finish(action: "close" | "eject") {
    if (this.state.busy) {
      this.target = this.state.device;
      this.modal = action;
      return;
    }
    return this.request(async () => {
      if (action === "close") await postJson("/api/window/close");
      else await postJson("/api/kindle/eject", { device: this.state.device });
    });
  }

  async wait(cancel: boolean) {
    const action = this.modal;
    if (action !== "close" && action !== "eject") return;
    this.modal = "";
    this.after = action;
    if (cancel) await this.control("cancel");
  }
}
