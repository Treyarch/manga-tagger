// @vitest-environment happy-dom
import { mount, tick, unmount } from "svelte";
import { afterEach, describe, expect, it, vi } from "vitest";
import { KindleClient, decision, fileSize, type Book } from "../kindle.svelte";
import KindleSidebar from "./KindleSidebar.svelte";
import { dismissToast, listToasts } from "../toast";
import KindleShelf from "./KindleShelf.svelte";
import KindleDialogs from "./KindleDialogs.svelte";
import App from "../../App.svelte";

const book: Book = {
  file: "Manga Tagger/A/A v01.kfx",
  id: "a",
  title: "A v01",
  managed: true,
  local: "/library/a.cbz",
  series: "A",
  number: "1",
  size: 1024,
  updated: false,
  cover: "abc",
};
const other: Book = {
  ...book,
  id: "b",
  title: "Other",
  managed: false,
  local: "",
  file: "other.pdf",
};
const entry = {
  title: "A",
  path: book.local,
  target: book.file,
  previous: book,
  skip: "",
  direction: "rtl",
};
let root: ReturnType<typeof mount>;
function button(label: string) {
  return Array.from(document.querySelectorAll("button")).find(
    (el) => el.textContent?.trim() === label,
  );
}
function client() {
  const c = new KindleClient();
  c.state.device = "reader";
  c.state.books = [book, other];
  return c;
}

afterEach(async () => {
  if (root) await unmount(root);
  for (const toast of listToasts()) dismissToast(toast.id);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("Kindle", () => {
  it("starts offline and keeps transfer failures separate from connection status", () => {
    const c = new KindleClient();
    expect(c.connectionLabel).toBe("Disconnected");
    c.state.device = "reader";
    c.state.queue = [{ ...entry, state: "Failed", detail: "Conversion failed", progress: 0 }];
    expect(c.connectionLabel).toBe("Connected");
  });

  it.each([
    ["Connected", "bg-green-600"],
    ["Disconnected", "bg-gray-500"],
    ["Choose a Kindle", "bg-gray-500"],
    ["Connection error", "bg-red-600"],
  ])("shows %s in the Kindle menu and heading and restores local actions", async (label, color) => {
    const c = client();
    if (label !== "Connected") c.state.device = "";
    if (label === "Choose a Kindle" || label === "Connection error") {
      c.state.devices = ["a", "b"].map((id) => ({ id, profile: "Basic" }));
    }
    if (label === "Connection error") c.state.error = "Unable to scan device";
    function expectDot() {
      const dot = button("Kindle")!.querySelector('[role="img"]');
      expect(dot?.getAttribute("aria-label")).toBe(label);
      expect(dot?.getAttribute("title")).toBe(label);
      expect(dot?.classList.contains("rounded-full")).toBe(true);
      expect(dot?.classList.contains(color)).toBe(true);
    }
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async (path: string) =>
          new Response(
            JSON.stringify(
              path === "/api/kindle"
                ? c.state
                : path === "/api/library"
                  ? { places: [], volumes: [] }
                  : null,
            ),
          ),
      ),
    );
    root = mount(App, {
      target: document.body,
      intro: false,
      props: {
        initialConfig: {
          library_roots: [],
          excluded_folders: [],
          scan_subfolders: true,
          keep_cbr_original: true,
          write_poster_on_save: true,
          auto_save_metadata_on_switch: false,
          comicvine_api_key: "",
          nautiljon_base_url: "",
          nautiljon_api_key: "",
          title_languages: [],
          enabled_providers: [],
          theme: "light",
          animate_interface: false,
        },
        appVersion: "0.4.0",
        initialSystemTheme: null,
      },
    });
    await vi.waitFor(() =>
      expect(document.querySelector('[aria-label="Send to Kindle"]')).toBeTruthy(),
    );
    expect(button("My library")!.querySelector('[role="img"]')).toBeNull();
    button("My library")!.click();
    await vi.waitFor(expectDot);
    button("Kindle")!.click();
    await tick();
    expectDot();
    expect(document.querySelector('[aria-label="Add folder"]')).toBeNull();
    expect(document.querySelector('[aria-label="Eject Kindle"]')).toBeTruthy();
    button("Kindle")!.click();
    await tick();
    button("My library")!.click();
    await tick();
    expect(document.querySelector('[aria-label="Add folder"]')).toBeTruthy();
  });

  it.each(["list", "grid"] as const)("restricts removal to managed books in %s", async (view) => {
    const c = client();
    const showLocal = vi.fn();
    root = mount(KindleShelf, { target: document.body, props: { client: c, view, showLocal } });
    await tick();
    const rows = document.querySelectorAll<HTMLButtonElement>("main button");
    rows[1].click();
    await tick();
    expect(button("Remove from Kindle")).toBeUndefined();
    rows[0].click();
    await tick();
    button("Show in My library")!.click();
    expect(showLocal).toHaveBeenCalledWith(book.local);
    button("Remove from Kindle")!.click();
    expect(c.modal).toBe("remove");
    c.state.device = "";
    await tick();
    expect(button("Remove from Kindle")!.disabled).toBe(true);
    expect(document.body.textContent).toContain("Disconnected");
    expect(document.querySelector("img")?.getAttribute("src")).toContain("/api/kindle/covers/");
    expect(c.copies.size).toBe(0);
  });

  it("skips existing books unless replacement is explicit", async () => {
    const c = client();
    c.plan = { device: "reader", token: "plan", profile: "basic", entries: [entry] };
    c.modal = "send";
    root = mount(KindleDialogs, { target: document.body, props: { client: c, save: vi.fn() } });
    await tick();
    expect(c.eligible).toBe(0);
    expect(document.body.textContent).toContain("Already on Kindle");
    document.querySelector<HTMLInputElement>("input")!.click();
    await tick();
    expect(c.eligible).toBe(1);
    expect(button("Send 1 volume")!.disabled).toBe(false);
    c.state.device = "changed";
    await tick();
    expect(button("Send 1 volume")!.disabled).toBe(true);
    expect(decision({ ...entry, skip: "Conflict" }, true)).toBe("Conflict");
    expect(fileSize(1024 ** 3)).toBe("1.0 GB");
  });

  it("offers a safe wait when ejecting an active device", async () => {
    const c = client();
    c.state.busy = true;
    c.finish("eject");
    expect(c.modal).toBe("eject");
    await c.wait(false);
    expect(c.after).toBe("eject");
    expect(c.canSend).toBe(false);
  });
});

describe("Refresh Kindle", () => {
  it.each([
    { books: [book], message: "1 removed" },
    { books: [], message: "2 removed" },
    { books: [book, other], message: "Book list unchanged" },
    { books: [book, { ...other, file: "new.pdf" }], message: "1 added, 1 removed" },
  ])("shows feedback while scanning and reports $message", async ({ books, message }) => {
    const c = client();
    const refreshed = { ...c.state, books };
    let finish!: (response: Response) => void;
    const scan = new Promise<Response>((resolve) => {
      finish = resolve;
    });
    const fetch = vi.fn(async (path: string) =>
      path === "/api/kindle/connect" ? scan : Response.json(refreshed),
    );
    vi.stubGlobal("fetch", fetch);
    root = mount(KindleSidebar, { target: document.body, props: { client: c } });
    await tick();
    const refresh = document.querySelector<HTMLButtonElement>('[aria-label="Refresh Kindle"]')!;
    refresh.click();
    await tick();
    expect(refresh.disabled).toBe(true);
    expect(c.connectionLabel).toBe("Connected");
    expect(document.body.textContent).toContain("Refreshing");
    refresh.click();
    expect(fetch).toHaveBeenCalledTimes(1);
    finish(Response.json(refreshed));
    await vi.waitFor(() => expect(refresh.disabled).toBe(false));
    expect(listToasts().at(-1)?.message).toContain(message);
    expect(c.state.books.map((b) => b.file)).toEqual(books.map((b) => b.file));
  });

  it("ignores an earlier poll failure after a successful refresh", async () => {
    const c = client();
    let fail!: (reason: Error) => void;
    const stale = new Promise<Response>((_, reject) => {
      fail = reject;
    });
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockReturnValueOnce(stale)
        .mockResolvedValueOnce(Response.json({ ...c.state, books: [book] })),
    );
    const poll = c.poll();
    await c.connect("reader");
    fail(new Error("Stale response"));
    await poll;
    expect(c.state.device).toBe("reader");
    expect(c.state.error).toBe("");
    expect(c.state.books).toHaveLength(1);
  });
});
