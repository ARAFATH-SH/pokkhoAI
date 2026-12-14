"use client";

import { useEffect, useRef, useState, type MouseEvent } from "react";
import styles from "./docs.module.css";

type TocItem = { id: string; title: string };

type DocsSidebarProps = { sections: TocItem[] };

type SearchResult = TocItem & { snippet: string };

function makeSnippet(text: string, matchIndex: number, matchLength: number): string {
  const start = Math.max(0, matchIndex - 45);
  const end = Math.min(text.length, matchIndex + matchLength + 75);
  return `${start > 0 ? "…" : ""}${text.slice(start, end).trim()}${end < text.length ? "…" : ""}`;
}

export default function DocsSidebar({ sections }: DocsSidebarProps) {
  const [activeId, setActiveId] = useState<string | null>(sections[0]?.id ?? null);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const progressRef = useRef<HTMLSpanElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const visible = new Set<string>();
    const elements = sections
      .map((section) => document.getElementById(section.id))
      .filter((element): element is HTMLElement => element !== null);

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) visible.add(entry.target.id);
          else visible.delete(entry.target.id);
        }

        const current = sections.find((section) => visible.has(section.id));
        if (current) setActiveId(current.id);
      },
      { rootMargin: "-10% 0px -70% 0px", threshold: [0, 0.25, 0.5, 0.75, 1] },
    );

    elements.forEach((element) => observer.observe(element));
    return () => observer.disconnect();
  }, [sections]);

  useEffect(() => {
    const fill = progressRef.current;
    let frame = 0;

    const update = () => {
      frame = 0;
      const scrollable = document.documentElement.scrollHeight - window.innerHeight;
      const progress = scrollable > 0 ? Math.min(1, Math.max(0, window.scrollY / scrollable)) : 0;
      if (fill) fill.style.transform = `scaleX(${progress})`;
    };

    const onScroll = () => {
      if (!frame) frame = window.requestAnimationFrame(update);
    };

    update();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);

    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        if (query) {
          setQuery("");
          setResults([]);
        }
        if (open) setOpen(false);
        return;
      }

      if (event.key !== "/" || event.metaKey || event.ctrlKey || event.altKey) return;

      const target = event.target as HTMLElement | null;
      const tag = target?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || target?.isContentEditable) return;

      event.preventDefault();
      searchRef.current?.focus();
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, query]);

  const normalized = query.trim().toLowerCase();

  const findSections = (needle: string): SearchResult[] => {
    if (!needle) return [];

    const found: SearchResult[] = [];
    for (const section of sections) {
      const element = document.getElementById(section.id);
      const text = (element?.textContent ?? "").replace(/\s+/g, " ").trim();
      const matchIndex = text.toLowerCase().indexOf(needle);
      const titleMatches = section.title.toLowerCase().includes(needle);

      if (matchIndex === -1 && !titleMatches) continue;

      const snippet =
        matchIndex === -1 ? makeSnippet(text, 0, 0) : makeSnippet(text, matchIndex, needle.length);

      found.push({ ...section, snippet });
    }

    return found;
  };

  const goTo = (event: MouseEvent<HTMLAnchorElement>, id: string) => {
    event.preventDefault();
    setOpen(false);
    setQuery("");
    setResults([]);
    setActiveId(id);

    const target = document.getElementById(id);
    if (!target) return;

    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    target.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
    window.history.replaceState(null, "", `#${id}`);
  };

  const search = (value: string) => {
    setQuery(value);
    setResults(findSections(value.trim().toLowerCase()));
    if (value) setOpen(true);
  };

  return (
    <>
      <div className={styles.progressTrack} aria-hidden="true">
        <span ref={progressRef} className={styles.progressFill} />
      </div>

      <nav className={styles.sidebar} aria-labelledby="toc-heading">
        <div className={styles.search}>
          <input
            ref={searchRef}
            type="search"
            className={styles.searchInput}
            placeholder="Search sections"
            aria-label="Search sections"
            value={query}
            onChange={(event) => search(event.target.value)}
            onKeyDown={(event) => {
              if (event.key !== "Escape") return;
              event.preventDefault();
              setQuery("");
              setResults([]);
            }}
          />
          <kbd className={styles.searchKbd} aria-hidden="true">
            /
          </kbd>
        </div>

        <button
          type="button"
          className={styles.tocToggle}
          aria-expanded={open}
          aria-controls="toc-panel"
          onClick={() => setOpen((value) => !value)}
        >
          <span>Contents</span>
          <span className={styles.tocToggleIcon} aria-hidden="true">
            {open ? "–" : "+"}
          </span>
        </button>

        <div
          id="toc-panel"
          className={open ? `${styles.tocPanel} ${styles.tocPanelOpen}` : styles.tocPanel}
        >
          <p className={styles.sidebarKicker}>Case file · Index</p>
          <h2 id="toc-heading" className={styles.sidebarTitle}>
            Contents
          </h2>

          {normalized ? (
            <div aria-live="polite">
              {results.length > 0 ? (
                <ol className={styles.tocList}>
                  {results.map((result) => (
                    <li key={result.id} className={styles.tocItem}>
                      <a
                        className={styles.searchResult}
                        href={`#${result.id}`}
                        onClick={(event) => goTo(event, result.id)}
                      >
                        <span className={styles.searchResultTitle}>{result.title}</span>
                        <span className={styles.searchSnippet}>{result.snippet}</span>
                      </a>
                    </li>
                  ))}
                </ol>
              ) : (
                <p className={styles.searchEmpty}>No sections match “{query.trim()}”.</p>
              )}
            </div>
          ) : (
            <ol className={styles.tocList}>
              {sections.map((section, index) => {
                const active = section.id === activeId;
                return (
                  <li key={section.id} className={styles.tocItem}>
                    <a
                      className={active ? `${styles.tocLink} ${styles.tocLinkActive}` : styles.tocLink}
                      href={`#${section.id}`}
                      aria-current={active ? "location" : undefined}
                      onClick={(event) => goTo(event, section.id)}
                    >
                      <span className={styles.tocIndex}>{String(index + 1).padStart(2, "0")}</span>
                      <span className={styles.tocText}>{section.title}</span>
                    </a>
                  </li>
                );
              })}
            </ol>
          )}
        </div>
      </nav>
    </>
  );
}
