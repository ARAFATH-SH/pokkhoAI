// Which text of a published update the client reads (no alias imports, so `node --test` loads this
// file directly; see tests/clientUpdateLanguage.test.mjs).
//
// A client summary is written in Bangla. When the lawyer also approved the English text, the
// update carries it as alt_title / alt_body with alt_language "en"; an English-language client then
// reads it (and gets the English PDF). Everyone else reads the text as written
// (the PDF labels follow the client's UI language).

export type UpdateLanguage = "en" | "bn";

export type UpdateTexts = {
  title: string;
  body: string;
  alt_title?: string | null;
  alt_body?: string | null;
  alt_language?: UpdateLanguage | null;
};

export type ChosenText = { title: string; body: string; pdfLanguage: UpdateLanguage };

export function chooseUpdateText(update: UpdateTexts, language: UpdateLanguage): ChosenText {
  const alt = update.alt_body?.trim();
  if (alt && update.alt_language === language) {
    return { title: update.alt_title?.trim() || update.title, body: update.alt_body ?? "", pdfLanguage: language };
  }
  // No approved alternative: the text stays as written; the PDF labels follow the UI language, as before.
  return { title: update.title, body: update.body, pdfLanguage: language };
}

/** The language a PDF link asks for; anything else is not a valid choice. */
export function pdfLanguageParam(value: string | null | undefined): UpdateLanguage | null {
  return value === "en" || value === "bn" ? value : null;
}
