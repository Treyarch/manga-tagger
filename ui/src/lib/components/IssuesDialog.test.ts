// @vitest-environment happy-dom
import { mount, tick, unmount } from "svelte";
import { afterEach, describe, expect, it, vi } from "vitest";

import IssuesDialog from "./IssuesDialog.svelte";

const seriesCover = "https://www.nautiljon.com/images/series.jpg";
const hint = "Volume details are loaded when you confirm your selection.";
let dialog: ReturnType<typeof mount>;

async function openPicker(
  provider = "nautiljon",
  preferredNumber = "42",
  filenameNumber = "03",
  thumbnails: Record<number, string> = {},
) {
  const onIssue = vi.fn();
  const onDismiss = vi.fn();
  const scroll = vi.spyOn(HTMLElement.prototype, "scrollIntoView").mockImplementation(() => {});
  const comicVine = provider === "comicvine";
  dialog = mount(IssuesDialog, {
    target: document.body,
    intro: false,
    props: {
      provider,
      series: {
        id: "series", title: "Series", year: "", credit: "", count: "40",
        summary: "", cover: seriesCover,
      },
      issues: Array.from({ length: 40 }, (_, i) => ({
        id: String(i + 1),
        number: String(i + 1),
        title: "Tome " + (i + 1),
        date: comicVine ? "2005-01" : "",
        summary: comicVine ? "Summary " + (i + 1) : "",
        cover: comicVine ? "https://example.org/" + (i + 1) + ".jpg" : thumbnails[i + 1] ?? "",
      })),
      preferredNumber,
      filenameNumber,
      loading: false,
      busy: false,
      onIssue,
      onDismiss,
    },
  });
  await tick();
  await tick();
  return { onIssue, onDismiss, scroll };
}

function row(id: number) {
  return document.querySelector<HTMLElement>('[data-issue-id="' + id + '"]')!;
}

function button(label: string) {
  return Array.from(document.querySelectorAll("button")).find(
    (item) => item.textContent?.trim() === label,
  )!;
}

function key(key: string) {
  document.querySelector('[role="listbox"]')!.dispatchEvent(
    new KeyboardEvent("keydown", { key, bubbles: true }),
  );
}

afterEach(async () => {
  if (dialog) await unmount(dialog);
  vi.restoreAllMocks();
});

describe("IssuesDialog", () => {
  describe.each(["nautiljon", "comicvine"])("%s preselection", (provider) => {
    it.each([
      ["02", "3", 2],
      ["", "03", 3],
      ["42", "", 1],
    ] as const)("uses form '%s' and filename '%s' to highlight %i", async (form, filename, expected) => {
      const { onIssue } = await openPicker(provider, form, filename);
      expect(row(expected).getAttribute("aria-selected")).toBe("true");
      expect(onIssue).not.toHaveBeenCalled();
    });
  });

  it("shows only the highlighted thumbnail and labels the fallback on failure", async () => {
    const thumbnails = {
      3: "https://www.nautiljon.com/imagesmin/manga_volumes/3.webp",
      4: "https://www.nautiljon.com/imagesmin/manga_volumes/4.webp",
    };
    const { onIssue } = await openPicker("nautiljon", "", "3", thumbnails);
    const image = () => document.querySelector("img")!;
    const proxy = (url: string) => "/api/cover?url=" + encodeURIComponent(url);
    expect(document.querySelectorAll("img")).toHaveLength(1);
    expect(image().getAttribute("src")).toBe(proxy(thumbnails[3]));
    expect(document.body.textContent).not.toContain("Series cover");
    key("ArrowDown");
    await tick();
    expect(image().getAttribute("src")).toBe(proxy(thumbnails[4]));
    image().dispatchEvent(new Event("error"));
    await tick();
    expect(image().getAttribute("src")).toBe(proxy(seriesCover));
    expect(document.body.textContent).toContain("Series cover");
    image().dispatchEvent(new Event("error"));
    await tick();
    expect(image()).toBeNull();
    row(3).click();
    await tick();
    expect(image().getAttribute("src")).toBe(proxy(thumbnails[3]));
    expect(onIssue).not.toHaveBeenCalled();
  });

  it("keeps browsing and cancellation local and shows the series cover", async () => {
    const { onIssue, onDismiss, scroll } = await openPicker();
    expect(row(3).getAttribute("aria-selected")).toBe("true");
    expect(scroll.mock.contexts.at(-1)).toBe(row(3));
    expect(document.body.textContent).toContain(hint);
    expect(document.querySelectorAll("th")).toHaveLength(2);
    expect(document.body.textContent).not.toContain("Date");
    const cover = document.querySelector("img");
    expect(cover?.getAttribute("src")).toBe("/api/cover?url=" + encodeURIComponent(seriesCover));
    row(35).click();
    await tick();
    key("ArrowDown");
    await tick();
    await tick();
    expect(row(36).getAttribute("aria-selected")).toBe("true");
    expect(scroll.mock.contexts.at(-1)).toBe(row(36));
    expect(document.querySelector("img")).toBe(cover);
    button("Cancel").click();
    expect(onDismiss).toHaveBeenCalledOnce();
    expect(onIssue).not.toHaveBeenCalled();
  });

  it.each(["OK", "Enter", "double-click"])("confirms only the chosen row via %s", async (action) => {
    const { onIssue } = await openPicker();
    if (action === "OK") button("OK").click();
    if (action === "Enter") key("Enter");
    if (action === "double-click") row(7).dispatchEvent(new MouseEvent("dblclick", { bubbles: true }));
    expect(onIssue).toHaveBeenCalledExactlyOnceWith(action === "double-click" ? "7" : "3");
  });

  it("keeps Comic Vine dates, summaries and individual covers", async () => {
    const { onIssue } = await openPicker("comicvine");
    expect(document.body.textContent).not.toContain(hint);
    expect(document.body.textContent).toContain("Date");
    expect(row(3).textContent).toContain("2005-01");
    expect(document.body.textContent).toContain("Summary 3");
    expect(document.querySelector("img")?.src).toBe("https://example.org/3.jpg");
    row(6).click();
    await tick();
    expect(document.body.textContent).toContain("Summary 6");
    expect(onIssue).not.toHaveBeenCalled();
  });
});
