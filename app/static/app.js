if ("serviceWorker" in navigator) {
  const assetVersion = document.documentElement.dataset.assetVersion || "";
  const swUrl = assetVersion ? `/sw.js?v=${encodeURIComponent(assetVersion)}` : "/sw.js";
  if (typeof navigator.serviceWorker.getRegistrations === "function") {
    navigator.serviceWorker.getRegistrations().then((registrations) => {
      for (const registration of registrations) {
        const scriptUrl = registration.active?.scriptURL
          || registration.waiting?.scriptURL
          || registration.installing?.scriptURL
          || "";
        if (scriptUrl.endsWith("/static/sw.js")) {
          registration.unregister().catch(() => {});
        }
      }
    }).catch(() => {});
  }
  if ("caches" in window && assetVersion) {
    caches.keys().then((names) => Promise.all(
      names
        .filter((name) => name.startsWith("rivulet-static-") && name !== `rivulet-static-${assetVersion}`)
        .map((name) => caches.delete(name)),
    )).catch(() => {});
  }
  navigator.serviceWorker.register(swUrl, { scope: "/" }).catch(() => {});
}

const forms = document.querySelectorAll("[data-paste-form]");
const UI_MESSAGES = window.RIVULET_UI || {};
const THEME_KEY = "colorTheme";
const THEME_VALUES = ["dark", "light", "auto"];
const PALETTE_KEY = "colorPalette";
const PALETTE_VALUES = ["classic", "workbench"];
const PALETTE_THEME_COLORS = {
  classic: { dark: "#08090a", light: "#f4f4f5" },
  workbench: { dark: "#10171b", light: "#edf1f0" },
};
const ACCOUNT_VIEW_KEY = "accountView";
const ACCOUNT_VIEW_VALUES = ["cards", "compact"];
const ACCOUNT_SIDEBAR_KEY = "accountSidebarCollapsed";
const historyDrawer = document.querySelector("[data-history-drawer]");
const stickerDrawer = document.querySelector("[data-sticker-drawer]");
const accountLayout = document.querySelector("[data-account-layout]");
const accountShell = document.querySelector("[data-account-view-default]");
const bookmarkDialog = document.querySelector("[data-bookmark-dialog]");
const tagsDialog = document.querySelector("[data-tags-dialog]");
const shareDialog = document.querySelector("[data-share-dialog]");
const commandPalette = document.querySelector("[data-command-palette]");
const notePreviewDialog = document.querySelector("[data-note-preview-dialog]");
const noteDialog = document.querySelector("[data-note-dialog]");
const preferencesForm = document.querySelector("[data-preferences-form]");
let publishWorkbench = null;

function themeLabel(themePreference) {
  return UI_MESSAGES.themeLabels?.[themePreference] || themePreference[0].toUpperCase() + themePreference.slice(1);
}

function paletteLabel(palette) {
  return UI_MESSAGES.paletteLabels?.[palette] || (palette === "workbench" ? "Workbench" : "Classic");
}

function formatMessage(template, replacements = {}) {
  return String(template || "").replace(/\{(\w+)\}/g, (_match, key) => String(replacements[key] ?? `{${key}}`));
}

function getAccountViewStorageKey() {
  return accountShell?.dataset.accountViewStorageKey || ACCOUNT_VIEW_KEY;
}

function applyTheme(themePreference) {
  const nextPreference = THEME_VALUES.includes(themePreference) ? themePreference : "auto";
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  const resolvedTheme = nextPreference === "auto" ? (prefersDark ? "dark" : "light") : nextPreference;

  document.documentElement.dataset.theme = resolvedTheme;
  document.documentElement.dataset.themePreference = nextPreference;

  const toggleLabel = formatMessage(UI_MESSAGES.themeToggleLabel || "Theme: {theme}", {
    theme: themeLabel(nextPreference),
  });
  for (const button of document.querySelectorAll("[data-theme-toggle]")) {
    button.setAttribute("aria-label", toggleLabel);
    button.setAttribute("title", toggleLabel);
    button.dataset.themePreference = nextPreference;
  }
  updateThemeMeta(resolvedTheme);
}

function updateThemeMeta(resolvedTheme) {
  const meta = document.querySelector('meta[name="theme-color"]');
  if (!meta) {
    return;
  }
  const palette = PALETTE_VALUES.includes(document.documentElement.dataset.palette)
    ? document.documentElement.dataset.palette
    : "classic";
  const colors = PALETTE_THEME_COLORS[palette] || PALETTE_THEME_COLORS.classic;
  meta.setAttribute("content", resolvedTheme === "dark" ? colors.dark : colors.light);
}

function currentThemePreference() {
  return localStorage.getItem(THEME_KEY) || document.documentElement.dataset.themePreference || "dark";
}

function cycleTheme() {
  const current = currentThemePreference();
  const nextIndex = (THEME_VALUES.indexOf(current) + 1) % THEME_VALUES.length;
  const nextTheme = THEME_VALUES[nextIndex];
  localStorage.setItem(THEME_KEY, nextTheme);
  applyTheme(nextTheme);
  showToast(formatMessage(UI_MESSAGES.themeToggleLabel || "Theme: {theme}", {
    theme: themeLabel(nextTheme),
  }));
}

function currentPalette() {
  const stored = localStorage.getItem(PALETTE_KEY);
  if (PALETTE_VALUES.includes(stored)) {
    return stored;
  }
  const fromRoot = document.documentElement.dataset.palette;
  return PALETTE_VALUES.includes(fromRoot) ? fromRoot : "classic";
}

function applyPalette(palette) {
  const nextPalette = PALETTE_VALUES.includes(palette) ? palette : "classic";
  document.documentElement.dataset.palette = nextPalette;
  for (const button of document.querySelectorAll("[data-palette-set]")) {
    const active = button.getAttribute("data-palette-set") === nextPalette;
    button.classList.toggle("is-on", active);
    button.setAttribute("aria-pressed", active ? "true" : "false");
  }
  const iconLink = document.querySelector('link[rel="icon"]');
  if (iconLink) {
    iconLink.setAttribute("href", nextPalette === "workbench" ? "/static/brand-owl-workbench.svg" : "/static/brand-owl.svg");
  }
  updateThemeMeta(document.documentElement.dataset.theme || "dark");
}

function setPalette(palette) {
  const nextPalette = PALETTE_VALUES.includes(palette) ? palette : "classic";
  localStorage.setItem(PALETTE_KEY, nextPalette);
  applyPalette(nextPalette);
  showToast(formatMessage(UI_MESSAGES.paletteToggleLabel || "Palette: {palette}", {
    palette: paletteLabel(nextPalette),
  }));
}

function cyclePalette() {
  const current = currentPalette();
  const nextIndex = (PALETTE_VALUES.indexOf(current) + 1) % PALETTE_VALUES.length;
  setPalette(PALETTE_VALUES[nextIndex]);
}

function triggerEditorLink(form, action) {
  const element = document.querySelector(`[data-editor-link="${action}"][data-editor-form="${form.id}"]`)
    || document.querySelector(`[data-editor-link="${action}"]`);
  if (!element) {
    return false;
  }

  if (element instanceof HTMLAnchorElement) {
    window.location.href = element.href;
    return true;
  }

  element.click();
  return true;
}

function execTextareaHistoryCommand(textarea, command) {
  if (!(textarea instanceof HTMLTextAreaElement) || typeof document.execCommand !== "function") {
    return false;
  }

  textarea.focus({ preventScroll: true });
  return document.execCommand(command);
}

function handleEditorShortcut(event, form, editor = null, textarea = null) {
  const primaryModifier = event.ctrlKey || event.metaKey;
  if (!primaryModifier && !event.altKey) {
    return false;
  }

  if (primaryModifier && !event.altKey && !event.shiftKey && event.code === "KeyS") {
    event.preventDefault();
    form.requestSubmit();
    return true;
  }

  if (primaryModifier && !event.altKey && !event.shiftKey && event.key === "Enter") {
    event.preventDefault();
    form.requestSubmit();
    return true;
  }

  if (primaryModifier && !event.altKey && !event.shiftKey && event.code === "KeyZ") {
    if (editor) {
      event.preventDefault();
      editor.getDoc().undo();
      return true;
    }

    return execTextareaHistoryCommand(textarea, "undo");
  }

  if (
    primaryModifier
    && !event.altKey
    && (
      (!event.shiftKey && event.code === "KeyY")
      || (event.shiftKey && event.code === "KeyZ")
    )
  ) {
    if (editor) {
      event.preventDefault();
      editor.getDoc().redo();
      return true;
    }

    return execTextareaHistoryCommand(textarea, "redo");
  }

  if (primaryModifier && event.shiftKey && !event.altKey && event.code === "KeyH") {
    event.preventDefault();
    setHistoryOpen(true);
    return true;
  }

  if (primaryModifier && event.shiftKey && !event.altKey && event.code === "KeyO") {
    event.preventDefault();
    return triggerEditorLink(form, "open");
  }

  if (primaryModifier && event.shiftKey && !event.altKey && event.code === "KeyL") {
    event.preventDefault();
    return triggerEditorLink(form, "changes");
  }

  if (!primaryModifier && event.altKey && !event.shiftKey && event.code === "KeyQ" && editor) {
    event.preventDefault();
    editor.foldCode(editor.getCursor());
    return true;
  }

  return false;
}

const dialogFocusOrigins = new WeakMap();

function rememberDialogOrigin(element) {
  if (!element) {
    return;
  }
  const active = typeof document !== "undefined" ? document.activeElement : null;
  if (active && active !== element && active !== document.body && !dialogFocusOrigins.has(element)) {
    dialogFocusOrigins.set(element, active);
  }
}

function restoreDialogFocus(element) {
  if (!element) {
    return;
  }
  const origin = dialogFocusOrigins.get(element);
  dialogFocusOrigins.delete(element);
  if (!origin || typeof origin.focus !== "function") {
    return;
  }
  if ("isConnected" in origin && !origin.isConnected) {
    return;
  }
  window.requestAnimationFrame(() => {
    try {
      origin.focus({ preventScroll: true });
    } catch {
      try {
        origin.focus();
      } catch {
        // Focus restoration is best-effort.
      }
    }
  });
}

function setDrawerOpen(drawer, isOpen, bodyClass) {
  if (!drawer) {
    return false;
  }
  const wasOpen = drawer.getAttribute("data-open") === "true";
  if (isOpen && !wasOpen) {
    rememberDialogOrigin(drawer);
  }
  drawer.setAttribute("data-open", isOpen ? "true" : "false");
  drawer.setAttribute("aria-hidden", isOpen ? "false" : "true");
  if (bodyClass) {
    document.body.classList.toggle(bodyClass, isOpen);
  }
  if (!isOpen && wasOpen) {
    restoreDialogFocus(drawer);
  }
  return wasOpen;
}

function setHistoryOpen(isOpen) {
  setDrawerOpen(historyDrawer, isOpen, "history-open");
}

function setStickerDrawerOpen(isOpen) {
  setDrawerOpen(stickerDrawer, isOpen, "sticker-open");

  if (isOpen) {
    const input = stickerDrawer?.querySelector("[data-sticker-input]");
    if (input instanceof HTMLInputElement) {
      window.requestAnimationFrame(() => input.focus());
    }
  }
}

function setShareDialogOpen(isOpen) {
  setDrawerOpen(shareDialog, isOpen, "share-open");
}

function setBookmarkDialogOpen(isOpen) {
  setDrawerOpen(bookmarkDialog, isOpen, "bookmark-open");

  if (isOpen) {
    const input = bookmarkDialog?.querySelector('[data-bookmark-input="url"]')
      || bookmarkDialog?.querySelector('[data-bookmark-input="title"]');
    if (input instanceof HTMLInputElement || input instanceof HTMLTextAreaElement) {
      window.requestAnimationFrame(() => {
        input.focus();
        if (input instanceof HTMLInputElement) {
          input.select();
        }
      });
    }
  }
}

function setTagsDialogOpen(isOpen) {
  setDrawerOpen(tagsDialog, isOpen, "tags-open");

  if (isOpen) {
    const input = tagsDialog?.querySelector("[data-tags-input]");
    if (input instanceof HTMLInputElement) {
      window.requestAnimationFrame(() => {
        input.focus();
        input.select();
      });
    }
  }
}

function setNotePreviewDialogOpen(isOpen) {
  setDrawerOpen(notePreviewDialog, isOpen, "note-preview-open");

  if (isOpen) {
    const button = notePreviewDialog?.querySelector("[data-note-preview-close]");
    if (button instanceof HTMLButtonElement) {
      window.requestAnimationFrame(() => {
        button.focus();
      });
    }
  }
}

function setNoteDialogOpen(isOpen) {
  setDrawerOpen(noteDialog, isOpen, "note-open");

  if (isOpen) {
    const textarea = noteDialog?.querySelector('[data-note-input="content"]');
    if (textarea instanceof HTMLTextAreaElement) {
      window.requestAnimationFrame(() => {
        textarea.focus();
      });
    }
  }
}

function populateBookmarkDialog(button = null) {
  if (!bookmarkDialog) {
    return;
  }

  const mode = button?.getAttribute("data-bookmark-mode") || "create";
  const action = button?.getAttribute("data-bookmark-action") || "/account/bookmarks";
  const heading = button?.getAttribute("data-bookmark-heading") || UI_MESSAGES.newBookmark || "New bookmark";
  const caption = button?.getAttribute("data-bookmark-caption") || UI_MESSAGES.bookmarkCaption || "Save a private link for quick access.";
  const filterTag = button?.getAttribute("data-bookmark-filter") || "";
  const values = {
    title: button?.getAttribute("data-bookmark-value-title") || "",
    url: button?.getAttribute("data-bookmark-value-url") || "",
    description: button?.getAttribute("data-bookmark-value-description") || "",
    tags: (button?.getAttribute("data-bookmark-value-tags") || "").trim(),
  };

  const titleNode = bookmarkDialog.querySelector("[data-bookmark-dialog-title]");
  const captionNode = bookmarkDialog.querySelector("[data-bookmark-dialog-caption]");
  const submitNode = bookmarkDialog.querySelector("[data-bookmark-submit]");
  const form = bookmarkDialog.querySelector("[data-bookmark-form]");
  const filterInput = bookmarkDialog.querySelector("[data-bookmark-form-filter]");
  const errorNode = bookmarkDialog.querySelector(".message.error");

  if (titleNode) {
    titleNode.textContent = heading;
  }
  if (captionNode) {
    captionNode.textContent = caption;
  }
  if (submitNode) {
    submitNode.textContent = mode === "edit"
      ? (UI_MESSAGES.saveChanges || "Save changes")
      : (UI_MESSAGES.saveBookmark || "Save bookmark");
  }
  if (form instanceof HTMLFormElement) {
    form.action = action;
  }
  if (filterInput instanceof HTMLInputElement) {
    filterInput.value = filterTag;
  }
  for (const [field, value] of Object.entries(values)) {
    const input = bookmarkDialog.querySelector(`[data-bookmark-input="${field}"]`);
    if (input instanceof HTMLInputElement || input instanceof HTMLTextAreaElement) {
      input.value = value;
    }
  }
  if (errorNode instanceof HTMLElement) {
    errorNode.hidden = true;
  }
}

function populateNoteDialog(button = null) {
  if (!noteDialog) {
    return;
  }

  const action = button?.getAttribute("data-note-action") || "/account/notes";
  const heading = button?.getAttribute("data-note-heading") || UI_MESSAGES.newNote || "New note";
  const filterTag = button?.getAttribute("data-note-filter") || "";
  const noteTitle = button?.getAttribute("data-note-value-title") || "";
  const values = {
    content: button?.getAttribute("data-note-value-content") || "",
    tags: (button?.getAttribute("data-note-value-tags") || "").trim(),
  };

  const titleNode = noteDialog.querySelector("[data-note-dialog-title]");
  const form = noteDialog.querySelector("[data-note-form]");
  const filterInput = noteDialog.querySelector("[data-note-form-filter]");
  const hiddenTitleInput = noteDialog.querySelector('input[type="hidden"][name="title"]');
  const errorNode = noteDialog.querySelector(".message.error");

  if (titleNode) {
    titleNode.textContent = heading;
  }
  if (form instanceof HTMLFormElement) {
    form.action = action;
  }
  if (filterInput instanceof HTMLInputElement) {
    filterInput.value = filterTag;
  }
  if (hiddenTitleInput instanceof HTMLInputElement) {
    hiddenTitleInput.value = noteTitle;
  }
  for (const [field, value] of Object.entries(values)) {
    const input = noteDialog.querySelector(`[data-note-input="${field}"]`);
    if (input instanceof HTMLInputElement || input instanceof HTMLTextAreaElement) {
      input.value = value;
    }
  }
  if (errorNode instanceof HTMLElement) {
    errorNode.hidden = true;
  }
}

function getCopyButtonLabel(button) {
  const label = button.querySelector("[data-btn-label]");
  return (label || button).textContent || "";
}

function setCopyButtonLabel(button, text) {
  const label = button.querySelector("[data-btn-label]");
  (label || button).textContent = text;
}

function copyButtonDefaultLabel(button) {
  if (!button.hasAttribute("data-copy-default-label")) {
    button.setAttribute("data-copy-default-label", getCopyButtonLabel(button));
  }
  return button.getAttribute("data-copy-default-label") || "";
}

function showCopyFeedback(scope) {
  if (!scope) {
    return;
  }
  const feedback = scope.querySelector("[data-share-copied]");
  if (!feedback) {
    return;
  }
  feedback.classList.add("is-on");
  window.setTimeout(() => feedback.classList.remove("is-on"), 2000);
}

function populateShareDialog(button) {
  if (!shareDialog || !button) {
    return;
  }

  const title = button.getAttribute("data-share-title") || UI_MESSAGES.pasteLinks || "Paste links";
  const slug = button.getAttribute("data-share-slug") || "";
  const sub = button.getAttribute("data-share-sub") || slug;
  let publicUrl = button.getAttribute("data-share-public-url") || "";
  let rawUrl = button.getAttribute("data-share-raw-url") || "";
  const pdfUrl = button.getAttribute("data-share-pdf-url") || "";
  let editUrl = button.getAttribute("data-share-edit-url") || "";
  const hasRaw = button.getAttribute("data-share-has-raw") === "true";
  const hasPdf = button.getAttribute("data-share-has-pdf") === "true";
  const hasEdit = button.getAttribute("data-share-has-edit") !== "false";
  const isEncrypted = button.getAttribute("data-share-encrypted") === "true";
  const keyFragment = isEncrypted && window.location.hash && window.location.hash.indexOf("#key=") === 0
    ? window.location.hash
    : "";
  const withKey = (value) => {
    if (!value || !keyFragment || value.indexOf("#key=") !== -1) {
      return value;
    }
    return value + keyFragment;
  };
  publicUrl = withKey(publicUrl);
  rawUrl = withKey(rawUrl);
  editUrl = withKey(editUrl);

  const titleNode = shareDialog.querySelector("[data-share-dialog-title]");
  const slugNode = shareDialog.querySelector("[data-share-dialog-slug]");
  if (titleNode) {
    titleNode.textContent = title;
  }
  if (slugNode) {
    slugNode.textContent = sub || slug;
  }

  for (const [field, value] of Object.entries({ public: publicUrl, raw: rawUrl, pdf: pdfUrl, edit: editUrl })) {
    const input = shareDialog.querySelector(`[data-share-input="${field}"]`);
    const display = shareDialog.querySelector(`[data-share-display="${field}"]`);
    const copyButton = shareDialog.querySelector(`[data-share-copy="${field}"]`);
    if (input) {
      input.value = value;
    }
    if (display) {
      display.textContent = value;
    }
    if (copyButton) {
      copyButton.setAttribute("data-copy", value);
      copyButton.classList.remove("is-copy-error");
      const defaultLabel = copyButtonDefaultLabel(copyButton);
      setCopyButtonLabel(
        copyButton,
        field === "public" && copyButton.hasAttribute("data-share-main-copy")
          ? defaultLabel
          : (UI_MESSAGES.copy || "Copy"),
      );
    }
  }

  const pdfLink = shareDialog.querySelector("[data-share-pdf-link]");
  if (pdfLink) {
    pdfLink.setAttribute("href", pdfUrl);
  }

  const rowVisibility = { raw: hasRaw, pdf: hasPdf, edit: hasEdit };
  for (const [field, visible] of Object.entries(rowVisibility)) {
    const row = shareDialog.querySelector(`[data-share-row="${field}"]`);
    if (row) {
      row.hidden = !visible;
    }
  }

  const warn = shareDialog.querySelector("[data-share-warn]");
  if (warn) {
    warn.hidden = !hasEdit;
  }

  for (const feedback of shareDialog.querySelectorAll("[data-share-copied]")) {
    feedback.classList.remove("is-on");
  }
}

function populateTagsDialog(button) {
  if (!tagsDialog || !button) {
    return;
  }

  const action = button.getAttribute("data-tags-action") || "";
  const slug = button.getAttribute("data-tags-slug") || "";
  const title = button.getAttribute("data-tags-title") || slug || UI_MESSAGES.editTags || "Edit tags";
  const value = (button.getAttribute("data-tags-value") || "").trim();
  const tab = button.getAttribute("data-tags-tab") || "saved";
  const filterTag = button.getAttribute("data-tags-filter") || "";

  const titleNode = tagsDialog.querySelector("[data-tags-dialog-title]");
  const slugNode = tagsDialog.querySelector("[data-tags-dialog-slug]");
  const form = tagsDialog.querySelector("[data-tags-form]");
  const input = tagsDialog.querySelector("[data-tags-input]");
  const tabInput = tagsDialog.querySelector("[data-tags-form-tab]");
  const filterInput = tagsDialog.querySelector("[data-tags-form-filter]");

  if (titleNode) {
    titleNode.textContent = title;
  }
  if (slugNode) {
    slugNode.textContent = slug;
  }
  if (form instanceof HTMLFormElement) {
    form.action = action || `/account/tags/${slug}`;
  }
  if (input instanceof HTMLInputElement) {
    input.value = value;
  }
  if (tabInput instanceof HTMLInputElement) {
    tabInput.value = tab;
  }
  if (filterInput instanceof HTMLInputElement) {
    filterInput.value = filterTag;
  }
}

function populateNotePreviewDialog(button) {
  if (!notePreviewDialog || !button) {
    return;
  }

  const card = button.closest(".account-card");
  let payload = card?.querySelector("[data-note-preview-payload]") || null;
  const noteId = button.getAttribute("data-note-id") || "";
  if (!payload && noteId) {
    for (const candidate of document.querySelectorAll(".account-card")) {
      const rich = candidate.querySelector(".account-note-rich[data-note-id]");
      if (rich && rich.getAttribute("data-note-id") === noteId) {
        payload = candidate.querySelector("[data-note-preview-payload]");
        break;
      }
    }
  }
  const title = button.getAttribute("data-note-preview-title") || UI_MESSAGES.note || "Note";
  const meta = button.getAttribute("data-note-preview-meta") || "";
  const updated = button.getAttribute("data-note-preview-updated") || "";

  const titleNode = notePreviewDialog.querySelector("[data-note-preview-title]");
  const metaNode = notePreviewDialog.querySelector("[data-note-preview-meta]");
  const updatedNode = notePreviewDialog.querySelector("[data-note-preview-updated]");
  const contentNode = notePreviewDialog.querySelector("[data-note-preview-content]");

  if (titleNode) {
    titleNode.textContent = title;
  }
  if (metaNode) {
    metaNode.textContent = meta;
  }
  if (updatedNode) {
    updatedNode.textContent = updated
      ? formatMessage(UI_MESSAGES.updatedAt || "Updated {date}", { date: updated })
      : "";
  }
  if (contentNode instanceof HTMLElement) {
    if (payload instanceof HTMLElement) {
      contentNode.replaceChildren(...payload.cloneNode(true).childNodes);
    } else {
      const empty = document.createElement("p");
      empty.textContent = UI_MESSAGES.noContent || "No content";
      contentNode.replaceChildren(empty);
    }
    contentNode.dataset.noteId = button.getAttribute("data-note-id") || "";
  }
}

function normalizeAccountViewPreference(value) {
  if (value === "list") {
    return "compact";
  }
  return ACCOUNT_VIEW_VALUES.includes(value) ? value : "cards";
}

function setAccountView(viewPreference) {
  if (!accountShell) {
    return;
  }

  const defaultView = normalizeAccountViewPreference(accountShell.dataset.accountViewDefault || "cards");
  const nextView = ACCOUNT_VIEW_VALUES.includes(viewPreference) ? viewPreference : defaultView;
  accountShell.dataset.accountView = nextView;

  for (const button of document.querySelectorAll("[data-account-view-toggle]")) {
    const isActive = button.dataset.view === nextView;
    button.dataset.active = isActive ? "true" : "false";
    button.setAttribute("aria-pressed", isActive ? "true" : "false");
    button.classList.toggle("is-on", isActive);
  }
}

function setAccountSidebarCollapsed(isCollapsed) {
  if (!accountLayout) {
    return;
  }

  accountLayout.dataset.accountSidebarCollapsed = isCollapsed ? "true" : "false";
}

function getAssociatedField(form, name) {
  return document.querySelector(`[form="${form.id}"][name="${name}"]`) || form.querySelector(`[name="${name}"]`);
}

function isSyntaxAutoManaged(syntaxField) {
  return syntaxField.value === "auto" || syntaxField.dataset.syntaxManagement === "auto";
}

function readEditorValue(form, textarea) {
  const editor = form?._rivuletEditor;
  if (editor && typeof editor.getValue === "function") {
    return editor.getValue();
  }
  return textarea ? textarea.value : "";
}

function isEncryptedEditorContext(form, encryptToggle = null) {
  if (form?.dataset?.encrypted === "true") {
    return true;
  }
  const toggle = encryptToggle || form?.querySelector?.("[data-encrypt-toggle]");
  return Boolean(toggle && toggle.checked && !toggle.disabled);
}

function createSyntaxAutoDetector(form, textarea, syntaxField, modeField, editor) {
  let syntaxTimer = null;
  let syntaxSequence = 0;
  let syntaxAbort = null;
  const csrfField = form.querySelector('input[name="csrf_token"]');
  const encryptToggle = form.querySelector("[data-encrypt-toggle]");

  const cancelPending = () => {
    window.clearTimeout(syntaxTimer);
    syntaxTimer = null;
    syntaxSequence += 1;
    if (syntaxAbort) {
      syntaxAbort.abort();
      syntaxAbort = null;
    }
  };

  const isModeSkipped = () => Boolean(modeField && ["markdown", "link"].includes(modeField.value));

  const refreshLanguage = () => {
    updateEditorLanguage(editor, syntaxField, modeField);
    if (typeof form._rivuletPreviewRefresh === "function") {
      form._rivuletPreviewRefresh();
    }
  };

  const applyDetected = (value) => {
    if (!syntaxField || !isSyntaxAutoManaged(syntaxField)) {
      return;
    }
    if (value && syntaxField.value !== value) {
      syntaxField.value = value;
      syntaxField.dataset.syntaxManagement = "auto";
    }
    refreshLanguage();
  };

  const detectNow = async () => {
    if (!syntaxField || !isSyntaxAutoManaged(syntaxField)) {
      return;
    }
    if (isModeSkipped() || isEncryptedEditorContext(form, encryptToggle)) {
      return;
    }
    const content = readEditorValue(form, textarea);
    const requestId = ++syntaxSequence;
    if (syntaxAbort) {
      syntaxAbort.abort();
    }
    syntaxAbort = new AbortController();
    const body = new URLSearchParams();
    body.set("content", content);
    body.set("csrf_token", csrfField?.value || "");
    try {
      const response = await fetch("/detect-syntax", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8" },
        body: body.toString(),
        credentials: "same-origin",
        signal: syntaxAbort.signal,
      });
      if (!response.ok) {
        return;
      }
      const data = await response.json();
      if (requestId !== syntaxSequence) {
        return;
      }
      if (!isSyntaxAutoManaged(syntaxField) || isModeSkipped() || isEncryptedEditorContext(form, encryptToggle)) {
        return;
      }
      if (data && typeof data.syntax === "string") {
        applyDetected(data.syntax);
      }
    } catch (error) {
      if (error?.name !== "AbortError") {
        // Keep the previous state; the server resolves "auto" on save.
      }
    }
  };

  const schedule = (delay = 180) => {
    if (!syntaxField || !isSyntaxAutoManaged(syntaxField)) {
      return;
    }
    if (isModeSkipped() || isEncryptedEditorContext(form, encryptToggle)) {
      return;
    }
    window.clearTimeout(syntaxTimer);
    syntaxTimer = window.setTimeout(detectNow, delay);
  };

  const resetForSkippedMode = () => {
    cancelPending();
    if (syntaxField && isSyntaxAutoManaged(syntaxField) && syntaxField.value !== "auto") {
      syntaxField.value = "auto";
      syntaxField.dataset.syntaxManagement = "auto";
      refreshLanguage();
    }
  };

  if (syntaxField) {
    syntaxField.addEventListener("change", () => {
      syntaxField.dataset.syntaxManagement = syntaxField.value === "auto" ? "auto" : "manual";
      if (syntaxField.value === "auto") {
        schedule(0);
        return;
      }
      cancelPending();
      refreshLanguage();
    });
  }

  if (modeField) {
    modeField.addEventListener("change", () => {
      if (syntaxField && isSyntaxAutoManaged(syntaxField)) {
        if (isModeSkipped()) {
          resetForSkippedMode();
        } else {
          schedule(0);
        }
      }
      refreshLanguage();
    });
  }

  const resetOnSubmit = () => {
    if (syntaxField && syntaxField.dataset.syntaxManagement === "auto") {
      syntaxField.value = "auto";
    }
  };

  return { schedule, cancelPending, resetOnSubmit, detectNow };
}

function registerCodeMirrorModes() {
  if (typeof window.CodeMirror === "undefined" || window.CodeMirror._rivuletModesRegistered) {
    return;
  }

  const cm = window.CodeMirror;
  const jsonPropertyPattern = /^"(?:[^\\"]|\\.)*"\s*(?=:)/;
  const yamlPropertyPattern = /^(?:[A-Za-z0-9_"'-][^:\n]*?)(?=\s*:)/;

  cm.defineMode("rivulet-json", (config) =>
    cm.overlayMode(cm.getMode(config, { name: "javascript", json: true }), {
      token(stream) {
        if (stream.match(jsonPropertyPattern)) {
          return "property";
        }

        stream.next();
        return null;
      },
    }));

  cm.defineMode("rivulet-yaml", (config) =>
    cm.overlayMode(cm.getMode(config, "yaml"), {
      token(stream) {
        if (stream.sol()) {
          stream.eatSpace();
          stream.eatWhile(/-/);
          stream.eatSpace();
        }

        if (stream.match(yamlPropertyPattern)) {
          return "property";
        }

        stream.next();
        return null;
      },
    }));

  window.CodeMirror._rivuletModesRegistered = true;
}

function getEditorMode(syntax, mode) {
  if (mode === "link") {
    return null;
  }

  if (mode === "markdown" || syntax === "markdown" || syntax === "text" || syntax === "auto") {
    return null;
  }

  switch (syntax) {
    case "json":
      return "rivulet-json";
    case "javascript":
      return "javascript";
    case "typescript":
      return "text/typescript";
    case "yaml":
      return "rivulet-yaml";
    case "python":
      return "python";
    case "sql":
      return "text/x-sql";
    case "html":
      return "xml";
    case "css":
      return "css";
    case "bash":
      return "shell";
    default:
      return null;
  }
}

function shouldWrapEditor(mode, syntax) {
  return mode === "markdown" || syntax === "markdown";
}

function updateStatusSyntax(syntaxField) {
  const node = document.querySelector("[data-status-syntax]");
  if (!node || !syntaxField) {
    return;
  }
  node.textContent = syntaxField.value || "auto";
}

function updateEditorLanguage(editor, syntaxField, modeField) {
  if (!editor) {
    return;
  }

  const syntax = syntaxField?.value || "auto";
  const mode = modeField?.value || "auto";
  editor.setOption("mode", getEditorMode(syntax, mode));
  editor.setOption("lineWrapping", shouldWrapEditor(mode, syntax));
  updateStatusSyntax(syntaxField);
}

function getCharacterOffset(text, line, column) {
  if (!line || !column) {
    return 0;
  }

  const lines = text.split("\n");
  let offset = 0;
  for (let index = 0; index < line - 1 && index < lines.length; index += 1) {
    offset += lines[index].length + 1;
  }
  return Math.min(offset + Math.max(column - 1, 0), text.length);
}

function updateValidationMarker(wrapper, textarea) {
  const marker = wrapper.querySelector(".validation-line-marker");
  const line = Number(wrapper.dataset.validationLine || "");
  if (!marker || !line) {
    return;
  }

  const style = window.getComputedStyle(textarea);
  const lineHeight = Number.parseFloat(style.lineHeight) || 24;
  const paddingTop = Number.parseFloat(style.paddingTop) || 0;
  const top = paddingTop + (line - 1) * lineHeight - textarea.scrollTop;
  marker.style.top = `${top}px`;
  marker.style.height = `${lineHeight}px`;

  const isVisible = top + lineHeight >= 0 && top <= textarea.clientHeight;
  marker.style.display = isVisible ? "block" : "none";
}

function clearValidationState(wrapper, editor = null) {
  if (!wrapper) {
    return;
  }

  wrapper.classList.remove("has-validation-error");
  delete wrapper.dataset.validationLine;
  delete wrapper.dataset.validationColumn;

  const marker = wrapper.querySelector(".validation-line-marker");
  if (marker) {
    marker.style.display = "none";
  }

  if (!editor || !editor._rivuletValidationLineHandle) {
    return;
  }

  editor.removeLineClass(editor._rivuletValidationLineHandle, "background", "cm-validation-line");
  editor.removeLineClass(editor._rivuletValidationLineHandle, "wrap", "cm-validation-line-wrap");
  editor._rivuletValidationLineHandle = null;
}

function applyTextareaValidationHighlight(wrapper, textarea) {
  const line = Number(wrapper.dataset.validationLine || "");
  const column = Number(wrapper.dataset.validationColumn || "");
  if (!line) {
    return;
  }

  const style = window.getComputedStyle(textarea);
  const lineHeight = Number.parseFloat(style.lineHeight) || 24;
  const paddingTop = Number.parseFloat(style.paddingTop) || 0;
  textarea.scrollTop = Math.max(0, paddingTop + Math.max(line - 2, 0) * lineHeight - lineHeight);

  const offset = getCharacterOffset(textarea.value, line, column || 1);
  textarea.focus({ preventScroll: true });
  textarea.setSelectionRange(offset, Math.min(offset + 1, textarea.value.length));

  updateValidationMarker(wrapper, textarea);
}

function applyEditorValidationHighlight(wrapper, editor) {
  const line = Number(wrapper.dataset.validationLine || "");
  const column = Number(wrapper.dataset.validationColumn || "");
  if (!line) {
    return;
  }

  clearValidationState(wrapper, editor);
  wrapper.classList.add("has-validation-error");
  wrapper.dataset.validationLine = String(line);
  wrapper.dataset.validationColumn = String(column || "");

  const safeLine = Math.min(Math.max(line - 1, 0), Math.max(editor.lineCount() - 1, 0));
  const lineHandle = editor.getLineHandle(safeLine);
  if (!lineHandle) {
    return;
  }

  editor._rivuletValidationLineHandle = lineHandle;
  editor.addLineClass(lineHandle, "background", "cm-validation-line");
  editor.addLineClass(lineHandle, "wrap", "cm-validation-line-wrap");

  const lineText = editor.getLine(safeLine) || "";
  const from = { line: safeLine, ch: Math.min(Math.max((column || 1) - 1, 0), lineText.length) };
  const to = { line: safeLine, ch: Math.min(from.ch + 1, lineText.length) };

  window.requestAnimationFrame(() => {
    editor.focus();
    if (to.ch > from.ch) {
      editor.setSelection(from, to);
    } else {
      editor.setCursor(from);
    }
    editor.scrollIntoView({ from, to }, 120);
  });
}

function buildCodeEditor(form, textarea, syntaxField, modeField, wrapper) {
  if (typeof window.CodeMirror === "undefined") {
    return null;
  }

  const editor = window.CodeMirror.fromTextArea(textarea, {
    theme: "rivulet",
    mode: getEditorMode(syntaxField?.value || "auto", modeField?.value || "auto"),
    lineNumbers: true,
    lineWrapping: shouldWrapEditor(modeField?.value || "auto", syntaxField?.value || "auto"),
    styleActiveLine: true,
    matchBrackets: true,
    indentUnit: 2,
    tabSize: 2,
    indentWithTabs: false,
    smartIndent: true,
    foldGutter: true,
    gutters: ["CodeMirror-linenumbers", "CodeMirror-foldgutter"],
    extraKeys: {
      Tab(cm) {
        if (cm.somethingSelected()) {
          cm.indentSelection("add");
          return;
        }
        cm.replaceSelection("  ", "end", "+input");
      },
      "Shift-Tab"(cm) {
        cm.indentSelection("subtract");
      },
      "Ctrl-Z"(cm) {
        cm.getDoc().undo();
      },
      "Cmd-Z"(cm) {
        cm.getDoc().undo();
      },
      "Shift-Ctrl-Z"(cm) {
        cm.getDoc().redo();
      },
      "Shift-Cmd-Z"(cm) {
        cm.getDoc().redo();
      },
      "Ctrl-Y"(cm) {
        cm.getDoc().redo();
      },
      "Cmd-Y"(cm) {
        cm.getDoc().redo();
      },
      "Ctrl-S"() {
        form.requestSubmit();
      },
      "Cmd-S"() {
        form.requestSubmit();
      },
      "Ctrl-Enter"() {
        form.requestSubmit();
      },
      "Cmd-Enter"() {
        form.requestSubmit();
      },
      "Ctrl-Q"(cm) {
        cm.foldCode(cm.getCursor());
      },
    },
  });

  form._rivuletEditor = editor;
  textarea._rivuletEditor = editor;
  wrapper?.classList.add("is-editor-ready");
  updateEditorLanguage(editor, syntaxField, modeField);
  return editor;
}

function initializeCodeEditor(form, textarea, syntaxField, modeField, wrapper) {
  const editor = buildCodeEditor(form, textarea, syntaxField, modeField, wrapper);
  if (!editor) {
    return null;
  }

  const syntaxController = createSyntaxAutoDetector(form, textarea, syntaxField, modeField, editor);
  form._rivuletSyntax = syntaxController;

  editor.on("change", () => {
    clearValidationState(wrapper, editor);
    syntaxController.schedule();
  });

  editor.on("keydown", (_instance, event) => {
    handleEditorShortcut(event, form, editor, textarea);
  });

  form.addEventListener("submit", () => {
    syntaxController.resetOnSubmit();
    editor.save();
  });

  if (wrapper?.dataset.validationLine) {
    applyEditorValidationHighlight(wrapper, editor);
  }

  if (syntaxField && isSyntaxAutoManaged(syntaxField) && editor.getValue().trim()) {
    syntaxController.schedule(0);
  }

  return editor;
}

function initializePlainTextarea(form, textarea, syntaxField, modeField, wrapper) {
  if (wrapper?.dataset.validationLine) {
    applyTextareaValidationHighlight(wrapper, textarea);
    textarea.addEventListener("scroll", () => updateValidationMarker(wrapper, textarea));
  }

  const syntaxController = createSyntaxAutoDetector(form, textarea, syntaxField, modeField, null);
  form._rivuletSyntax = syntaxController;

  textarea.addEventListener("input", () => {
    clearValidationState(wrapper);
    syntaxController.schedule();
  });

  textarea.addEventListener("keydown", (event) => {
    if (event.key === "Tab") {
      event.preventDefault();
      const start = textarea.selectionStart;
      const end = textarea.selectionEnd;
      const value = textarea.value;
      textarea.value = `${value.slice(0, start)}  ${value.slice(end)}`;
      textarea.selectionStart = textarea.selectionEnd = start + 2;
    }

    if (handleEditorShortcut(event, form, null, textarea)) {
      return;
    }
  });

  form.addEventListener("submit", () => {
    syntaxController.resetOnSubmit();
  });

  if (syntaxField && isSyntaxAutoManaged(syntaxField) && textarea.value.trim()) {
    syntaxController.schedule(0);
  }
}

applyTheme(localStorage.getItem(THEME_KEY) || document.documentElement.dataset.themePreference || "dark");
applyPalette(localStorage.getItem(PALETTE_KEY) || document.documentElement.dataset.palette || "classic");
setHistoryOpen(false);
setBookmarkDialogOpen(bookmarkDialog?.getAttribute("data-open") === "true");
setNoteDialogOpen(noteDialog?.getAttribute("data-open") === "true");
setNotePreviewDialogOpen(false);
setAccountSidebarCollapsed(localStorage.getItem(ACCOUNT_SIDEBAR_KEY) === "true");
setAccountView(localStorage.getItem(getAccountViewStorageKey()) || accountShell?.dataset.accountViewDefault || "cards");

const mediaQuery = window.matchMedia("(prefers-color-scheme: dark)");
if (typeof mediaQuery.addEventListener === "function") {
  mediaQuery.addEventListener("change", () => {
    if ((localStorage.getItem(THEME_KEY) || document.documentElement.dataset.themePreference || "auto") === "auto") {
      applyTheme("auto");
    }
  });
}

for (const button of document.querySelectorAll("[data-theme-toggle]")) {
  button.addEventListener("click", () => {
    cycleTheme();
  });
}

for (const button of document.querySelectorAll("[data-palette-set]")) {
  button.addEventListener("click", () => {
    setPalette(button.getAttribute("data-palette-set"));
  });
}

for (const button of document.querySelectorAll("[data-history-open]")) {
  button.addEventListener("click", () => {
    setHistoryOpen(true);
  });
}

for (const button of document.querySelectorAll("[data-history-close]")) {
  button.addEventListener("click", () => {
    setHistoryOpen(false);
  });
}

for (const button of document.querySelectorAll("[data-sticker-open]")) {
  button.addEventListener("click", () => {
    setStickerDrawerOpen(true);
  });
}

for (const button of document.querySelectorAll("[data-sticker-close]")) {
  button.addEventListener("click", () => {
    setStickerDrawerOpen(false);
  });
}

if (stickerDrawer) {
  const field = stickerDrawer.querySelector("[data-sticker-field]");
  const listEl = stickerDrawer.querySelector("[data-sticker-list]");
  const input = stickerDrawer.querySelector("[data-sticker-input]");
  const addButton = stickerDrawer.querySelector("[data-sticker-add]");

  let stickers = [];
  try {
    const parsed = JSON.parse(field?.value || "[]");
    stickers = Array.isArray(parsed) ? parsed.filter((item) => typeof item === "string") : [];
  } catch {
    stickers = [];
  }

  const syncField = () => {
    if (field instanceof HTMLInputElement) {
      field.value = JSON.stringify(stickers);
    }
  };

  const renderStickers = () => {
    if (!listEl) {
      return;
    }
    listEl.innerHTML = "";
    if (stickers.length === 0) {
      const empty = document.createElement("p");
      empty.className = "history-empty";
      empty.textContent = UI_MESSAGES.stickerEmpty || "No stickers yet.";
      listEl.appendChild(empty);
      return;
    }
    stickers.forEach((text, index) => {
      const item = document.createElement("div");
      item.className = "sticker-item";
      const span = document.createElement("span");
      span.textContent = text;
      const removeButton = document.createElement("button");
      removeButton.type = "button";
      removeButton.className = "sticker-remove";
      removeButton.textContent = "×";
      removeButton.setAttribute("aria-label", UI_MESSAGES.removeSticker || "Remove sticker");
      removeButton.addEventListener("click", () => {
        stickers.splice(index, 1);
        syncField();
        renderStickers();
      });
      item.append(span, removeButton);
      listEl.appendChild(item);
    });
  };

  const addSticker = () => {
    if (!(input instanceof HTMLInputElement)) {
      return;
    }
    const value = input.value.trim().slice(0, 280);
    if (!value) {
      return;
    }
    stickers.push(value);
    input.value = "";
    syncField();
    renderStickers();
    input.focus();
  };

  addButton?.addEventListener("click", addSticker);
  input?.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      addSticker();
    }
  });

  renderStickers();
}

document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") {
    return;
  }
  closeAccountMenus();
  if (document.body.classList.contains("filters-open")) {
    closeAccountFilters();
    return;
  }
  const openDialogs = [
    historyDrawer,
    stickerDrawer,
    bookmarkDialog,
    tagsDialog,
    shareDialog,
    noteDialog,
    notePreviewDialog,
    commandPalette,
  ].filter((element) => element && element.getAttribute("data-open") === "true");
  if (openDialogs.length > 0) {
    setHistoryOpen(false);
    setStickerDrawerOpen(false);
    setBookmarkDialogOpen(false);
    setTagsDialogOpen(false);
    setShareDialogOpen(false);
    setNoteDialogOpen(false);
    setNotePreviewDialogOpen(false);
    setCommandPaletteOpen(false);
    return;
  }
  if (document.body.classList.contains("sheet-open")) {
    publishWorkbench?.closeSheet();
    return;
  }
  if (document.body.classList.contains("fullscreen-mode")) {
    setFullscreenMode(false);
    return;
  }
  if (document.body.classList.contains("quiet-mode")) {
    setQuietMode(false);
  }
});

registerCodeMirrorModes();

for (const form of forms) {
  const textarea = form.querySelector(".editor-source");
  if (!textarea) {
    continue;
  }

  if (form.dataset.encrypted === "true") {
    // Encrypted pastes are decrypted client-side into the bare textarea;
    // CodeMirror would initialize before decryption finishes.
    continue;
  }

  const syntaxField = getAssociatedField(form, "syntax");
  const modeField = getAssociatedField(form, "mode");
  const wrapper = textarea.closest(".editor-field");

  if (syntaxField && !syntaxField.dataset.syntaxManagement) {
    syntaxField.dataset.syntaxManagement = syntaxField.value === "auto" ? "auto" : "manual";
  }

  const editor = initializeCodeEditor(form, textarea, syntaxField, modeField, wrapper);
  if (!editor) {
    initializePlainTextarea(form, textarea, syntaxField, modeField, wrapper);
  }
}

async function copyTextToClipboard(value) {
  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    try {
      await navigator.clipboard.writeText(value);
      return true;
    } catch {
      // Fall through to the legacy selection-based fallback.
    }
  }
  try {
    const helper = document.createElement("textarea");
    helper.value = value;
    helper.setAttribute("readonly", "");
    helper.style.position = "fixed";
    helper.style.top = "-1000px";
    helper.style.opacity = "0";
    document.body.appendChild(helper);
    helper.select();
    const copied = typeof document.execCommand === "function" ? document.execCommand("copy") : false;
    helper.remove();
    return Boolean(copied);
  } catch {
    return false;
  }
}

for (const button of document.querySelectorAll("[data-copy]")) {
  copyButtonDefaultLabel(button);
  button.addEventListener("click", async () => {
    const value = button.getAttribute("data-copy");
    if (!value) {
      return;
    }
    const defaultLabel = copyButtonDefaultLabel(button);
    const copied = await copyTextToClipboard(value);
    setCopyButtonLabel(button, copied
      ? (UI_MESSAGES.copied || "Copied")
      : (UI_MESSAGES.copyFailed || "Copy failed"));
    button.classList.toggle("is-copy-error", !copied);
    if (copied) {
      showCopyFeedback(button.closest("[data-share-dialog]"));
      showCopyFeedback(button.closest("[data-copy-feedback-scope]"));
      showToast(UI_MESSAGES.copiedState || UI_MESSAGES.copied || "Copied");
    } else {
      showToast(UI_MESSAGES.copyFailed || "Copy failed");
    }
    setTimeout(() => {
      setCopyButtonLabel(button, defaultLabel);
      button.classList.remove("is-copy-error");
    }, 1400);
  });
}

function normalizeBookmarkUrl(value) {
  const trimmed = String(value || "").trim();
  if (!trimmed) {
    return trimmed;
  }
  if (/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(trimmed) || trimmed.startsWith("//")) {
    return trimmed;
  }
  return `https://${trimmed}`;
}

for (const form of document.querySelectorAll("[data-delete-form]")) {
  form.addEventListener("submit", (event) => {
    const label = form.getAttribute("data-delete-label") || UI_MESSAGES.thisItem || "this item";
    const confirmed = window.confirm(
      formatMessage(UI_MESSAGES.deleteConfirm || 'Delete "{label}"? This action cannot be undone.', { label }),
    );
    if (!confirmed) {
      event.preventDefault();
    }
  });
}

if (preferencesForm instanceof HTMLFormElement) {
  preferencesForm.addEventListener("submit", () => {
    const select = preferencesForm.querySelector('[name="theme_preference"]');
    if (!(select instanceof HTMLSelectElement)) {
      return;
    }

    localStorage.setItem(THEME_KEY, select.value || "dark");
  });
}

for (const button of document.querySelectorAll("[data-share-open]")) {
  button.addEventListener("click", () => {
    populateShareDialog(button);
    setShareDialogOpen(true);
  });
}

const bookmarkFormElement = bookmarkDialog?.querySelector("[data-bookmark-form]");
if (bookmarkFormElement instanceof HTMLFormElement) {
  bookmarkFormElement.addEventListener("submit", () => {
    const urlInput = bookmarkFormElement.querySelector('[data-bookmark-input="url"]');
    if (urlInput instanceof HTMLInputElement) {
      urlInput.value = normalizeBookmarkUrl(urlInput.value);
    }
  });
}

for (const button of document.querySelectorAll("[data-bookmark-open]")) {
  button.addEventListener("click", () => {
    populateBookmarkDialog(button);
    setBookmarkDialogOpen(true);
  });
}

for (const button of document.querySelectorAll("[data-bookmark-open-new]")) {
  button.addEventListener("click", () => {
    populateBookmarkDialog(button);
    setBookmarkDialogOpen(true);
  });
}

for (const button of document.querySelectorAll("[data-bookmark-close]")) {
  button.addEventListener("click", () => {
    setBookmarkDialogOpen(false);
  });
}

for (const button of document.querySelectorAll("[data-tags-open]")) {
  button.addEventListener("click", () => {
    populateTagsDialog(button);
    setTagsDialogOpen(true);
  });
}

for (const button of document.querySelectorAll("[data-tags-close]")) {
  button.addEventListener("click", () => {
    setTagsDialogOpen(false);
  });
}

for (const button of document.querySelectorAll("[data-share-close]")) {
  button.addEventListener("click", () => {
    setShareDialogOpen(false);
  });
}

for (const button of document.querySelectorAll("[data-note-preview-open]")) {
  button.addEventListener("click", () => {
    populateNotePreviewDialog(button);
    setNotePreviewDialogOpen(true);
  });
}

for (const button of document.querySelectorAll("[data-note-preview-close]")) {
  button.addEventListener("click", () => {
    setNotePreviewDialogOpen(false);
  });
}

for (const button of document.querySelectorAll("[data-note-open]")) {
  button.addEventListener("click", () => {
    populateNoteDialog(button);
    setNoteDialogOpen(true);
  });
}

for (const button of document.querySelectorAll("[data-note-open-new]")) {
  button.addEventListener("click", () => {
    populateNoteDialog(null);
    setNoteDialogOpen(true);
  });
}

for (const button of document.querySelectorAll("[data-note-close]")) {
  button.addEventListener("click", () => {
    setNoteDialogOpen(false);
  });
}

function toggleLinePrefix(textarea, prefix) {
  const value = textarea.value;
  const start = textarea.selectionStart;
  const end = textarea.selectionEnd;
  const lineStart = value.lastIndexOf("\n", start - 1) + 1;
  const nextBreak = value.indexOf("\n", end);
  const lineEnd = nextBreak === -1 ? value.length : nextBreak;

  const lines = value.slice(lineStart, lineEnd).split("\n");
  const nonEmpty = lines.filter((line) => line.trim().length > 0);
  const shouldRemove = nonEmpty.length > 0 && nonEmpty.every((line) => line.startsWith(prefix));

  const nextLines = lines.map((line) => {
    if (line.trim().length === 0) {
      return line;
    }
    return shouldRemove ? line.slice(prefix.length) : prefix + line;
  });

  const replacement = nextLines.join("\n");
  textarea.setRangeText(replacement, lineStart, lineEnd, "end");
  textarea.focus();
}

const NOTE_INSERT_PREFIXES = {
  checklist: "- [ ] ",
  list: "- ",
};

for (const button of document.querySelectorAll("[data-note-insert]")) {
  button.addEventListener("click", () => {
    const prefix = NOTE_INSERT_PREFIXES[button.getAttribute("data-note-insert")];
    const textarea = button.closest("form")?.querySelector('[data-note-input="content"]');
    if (prefix && textarea instanceof HTMLTextAreaElement) {
      toggleLinePrefix(textarea, prefix);
    }
  });
}

for (const form of document.querySelectorAll("[data-markdown-form]")) {
  const previewPanel = form.querySelector("[data-editor-preview]");
  const previewContent = form.querySelector("[data-preview-content]");
  const textarea = form.querySelector(".editor-source");
  if (!previewPanel || !previewContent || !textarea) continue;

  const modeField = getAssociatedField(form, "mode");
  const syntaxField = getAssociatedField(form, "syntax");
  const previewButtons = [...document.querySelectorAll("[data-preview-toggle]")];
  const csrfField = form.querySelector('input[name="csrf_token"]');
  const keyField = form.querySelector('input[name="key"]');
  const encryptToggle = form.querySelector("[data-encrypt-toggle]");
  const editor = form._rivuletEditor || null;

  let previewTimer = null;
  let previewRequestId = 0;
  let previewAbort = null;

  function isEncryptedContext() {
    return isEncryptedEditorContext(form, encryptToggle);
  }

  function currentContent() {
    return readEditorValue(form, textarea);
  }

  function renderLocalPreview(content) {
    previewContent.textContent = content;
  }

  function cancelPreviewWork() {
    window.clearTimeout(previewTimer);
    previewTimer = null;
    previewRequestId += 1;
    if (previewAbort) {
      previewAbort.abort();
      previewAbort = null;
    }
  }

  function refreshEditorLayout() {
    if (editor && typeof editor.refresh === "function") {
      window.requestAnimationFrame(() => editor.refresh());
    }
  }

  async function updatePreview(requestId, content) {
    if (requestId !== previewRequestId) return;
    if (isEncryptedContext()) {
      renderLocalPreview(content);
      return;
    }
    previewAbort = new AbortController();
    const controller = previewAbort;
    const body = new URLSearchParams();
    body.set("content", content);
    body.set("csrf_token", csrfField?.value || "");
    if (keyField?.value) body.set("key", keyField.value);
    try {
      const response = await fetch("/preview", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8" },
        body: body.toString(),
        credentials: "same-origin",
        signal: controller.signal,
      });
      if (!response.ok) throw new Error("Preview request failed");
      const html = await response.text();
      if (requestId !== previewRequestId || controller.signal.aborted) return;
      if (isEncryptedContext()) {
        renderLocalPreview(content);
        return;
      }
      // The server sanitizes this HTML with the same markdown + nh3 pipeline as paste views.
      previewContent.innerHTML = html;
    } catch (error) {
      if (error?.name === "AbortError" || requestId !== previewRequestId || controller.signal.aborted) return;
      renderLocalPreview(content);
    }
  }

  function schedulePreview(delay = 200) {
    previewRequestId += 1;
    const requestId = previewRequestId;
    if (previewAbort) {
      previewAbort.abort();
      previewAbort = null;
    }
    window.clearTimeout(previewTimer);
    previewTimer = window.setTimeout(() => {
      updatePreview(requestId, currentContent());
    }, delay);
  }

  function isMarkdownContext() {
    const mode = modeField?.value || "auto";
    const syntax = syntaxField?.value || "auto";
    return mode === "markdown" || (mode === "auto" && syntax === "markdown");
  }

  function updatePreviewAvailability() {
    const available = isMarkdownContext();
    for (const button of previewButtons) {
      button.hidden = false;
      button.disabled = !available;
      button.setAttribute("aria-pressed", available && !previewPanel.hidden ? "true" : "false");
      button.title = available
        ? (UI_MESSAGES.previewToggleTitle || "Toggle markdown preview")
        : (UI_MESSAGES.previewUnavailableTitle || "Switch Mode or Syntax to Markdown to preview");
    }
    if (!available) {
      if (!previewPanel.hidden) {
        previewPanel.hidden = true;
        for (const button of previewButtons) {
          button.classList.remove("is-active");
          button.setAttribute("aria-pressed", "false");
        }
      }
      cancelPreviewWork();
    }
  }

  form._rivuletPreviewRefresh = updatePreviewAvailability;

  for (const button of previewButtons) {
    button.addEventListener("click", () => {
      if (button.disabled) return;
      const mobile = typeof window.matchMedia === "function"
        && window.matchMedia("(max-width: 760px)").matches;
      if (!mobile && previewPanel.classList.contains("pane-prev") && !previewPanel.hidden) {
        for (const other of previewButtons) {
          other.classList.add("is-active");
          other.setAttribute("aria-pressed", "true");
        }
        schedulePreview(0);
        refreshEditorLayout();
        return;
      }
      const isHidden = previewPanel.hidden;
      previewPanel.hidden = !isHidden;
      for (const other of previewButtons) {
        other.classList.toggle("is-active", isHidden);
        other.setAttribute("aria-pressed", isHidden ? "true" : "false");
      }
      refreshEditorLayout();
      if (isHidden) {
        schedulePreview(0);
      } else {
        cancelPreviewWork();
      }
    });
  }

  const scheduleVisiblePreview = () => {
    if (!previewPanel.hidden && isMarkdownContext()) {
      schedulePreview();
    }
  };

  if (editor) {
    editor.on("change", scheduleVisiblePreview);
  }
  textarea.addEventListener("input", scheduleVisiblePreview);

  modeField?.addEventListener("change", () => {
    updatePreviewAvailability();
    scheduleVisiblePreview();
  });
  syntaxField?.addEventListener("change", () => {
    updatePreviewAvailability();
    scheduleVisiblePreview();
  });
  encryptToggle?.addEventListener("change", () => {
    if (!previewPanel.hidden && isMarkdownContext()) {
      schedulePreview(0);
    }
  });
  const mobileViewport = typeof window.matchMedia === "function"
    && window.matchMedia("(max-width: 760px)").matches;
  if (mobileViewport && previewPanel.classList.contains("pane-prev")) {
    previewPanel.hidden = true;
    refreshEditorLayout();
  }
  updatePreviewAvailability();
  if (!previewPanel.hidden && isMarkdownContext()) {
    schedulePreview(0);
  }
}

const pygmentsThemeSelect = document.querySelector("[data-pygments-theme-select]");
if (pygmentsThemeSelect) {
  pygmentsThemeSelect.addEventListener("change", () => {
    for (const block of document.querySelectorAll("[data-pygments-preview]")) {
      block.hidden = block.dataset.pygmentsPreview !== pygmentsThemeSelect.value;
    }
  });
}

function setTaskCheckboxState(el, checked) {
  el.checked = checked;
  // Keep the `checked` attribute (not just the live property) in sync too:
  // the note preview modal clones server-rendered payload nodes, which
  // serialize attributes, not the live IDL property.
  if (checked) {
    el.setAttribute("checked", "");
  } else {
    el.removeAttribute("checked");
  }
}

document.addEventListener("change", (event) => {
  const checkbox = event.target;
  if (!(checkbox instanceof HTMLInputElement) || !checkbox.matches(".task-checkbox") || checkbox.disabled) {
    return;
  }
  const container = checkbox.closest("[data-paste-slug], [data-note-id]");
  if (!container) {
    return;
  }

  const csrfToken = container.dataset.csrfToken || "";
  const toggleUrl = "noteId" in container.dataset
    ? `/account/notes/${container.dataset.noteId}/toggle`
    : `/toggle/${container.dataset.pasteSlug}`;

  const wasChecked = checkbox.checked;
  checkbox.disabled = true;
  const body = new FormData();
  body.set("task_index", checkbox.dataset.taskIndex);
  body.set("csrf_token", csrfToken);
  if (container.dataset.editKey) {
    body.set("key", container.dataset.editKey);
  }
  fetch(toggleUrl, { method: "POST", body, credentials: "same-origin" })
    .then((response) => {
      if (!response.ok) throw new Error("toggle failed");
      return response.json();
    })
    .then((data) => {
      setTaskCheckboxState(checkbox, data.checked);
      checkbox.disabled = false;
      const noteId = container.dataset.noteId;
      if (noteId) {
        const taskIndex = checkbox.dataset.taskIndex;
        const scopes = [
          ...document.querySelectorAll(`[data-note-id="${noteId}"]`),
          container.closest(".account-card")?.querySelector("[data-note-preview-payload]"),
        ];
        for (const scope of scopes) {
          const mirror = scope?.querySelector(`.task-checkbox[data-task-index="${taskIndex}"]`);
          if (mirror && mirror !== checkbox) {
            setTaskCheckboxState(mirror, data.checked);
          }
        }
      }
    })
    .catch(() => {
      setTaskCheckboxState(checkbox, !wasChecked);
      checkbox.disabled = false;
      window.alert(UI_MESSAGES.taskUpdateError || "Could not update the task. Try again.");
    });
});

// --- B.2 workbench interactions --------------------------------------------
let toastTimer = null;
let commandActiveIndex = -1;
const PUBLISH_PANEL_KEY = "publishPanel";

function isTypingTarget(target) {
  if (!target || !target.tagName) {
    return false;
  }
  const tag = target.tagName.toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") {
    return true;
  }
  return Boolean(target.isContentEditable);
}

function showToast(message) {
  const toast = document.querySelector("[data-toast]");
  if (!toast) {
    return;
  }
  toast.textContent = message || "";
  if (!message) {
    return;
  }
  toast.classList.add("is-on");
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => toast.classList.remove("is-on"), 2200);
}

function dispatchFieldChange(field) {
  if (!field || typeof field.dispatchEvent !== "function") {
    return;
  }
  let event = null;
  try {
    event = new Event("change", { bubbles: true });
  } catch {
    if (typeof document.createEvent === "function") {
      event = document.createEvent("Event");
      event.initEvent("change", true, true);
    }
  }
  if (event) {
    field.dispatchEvent(event);
  }
}

function initializeModLabels() {
  const nav = typeof navigator !== "undefined" ? navigator : {};
  const platform = (nav.userAgentData && nav.userAgentData.platform) || nav.platform || nav.userAgent || "";
  const isMac = /mac|iphone|ipad|ipod/i.test(String(platform));
  const modLabel = isMac ? "⌘" : "Ctrl";
  for (const node of document.querySelectorAll("[data-mod]")) {
    node.textContent = modLabel;
  }
  for (const node of document.querySelectorAll("[data-keyshortcut]")) {
    const raw = node.getAttribute("data-keyshortcut") || "";
    if (raw.indexOf("Mod+") === 0) {
      node.setAttribute("data-keyshortcut", `${modLabel}+${raw.slice(4)}`);
    }
  }
}

function updateStatusCounts(content) {
  const linesNode = document.querySelector("[data-status-lines]");
  const charsNode = document.querySelector("[data-status-chars]");
  const text = String(content || "");
  const lineCount = text ? text.split("\n").length : 0;
  if (linesNode) {
    linesNode.textContent = formatMessage(UI_MESSAGES.linesCount || "Lines: {count}", { count: lineCount });
  }
  if (charsNode) {
    charsNode.textContent = formatMessage(UI_MESSAGES.charsCount || "Chars: {count}", { count: text.length });
  }
}

function initializeEditorStatus(form) {
  const textarea = form.querySelector(".editor-source");
  if (!textarea) {
    return;
  }
  const editor = form._rivuletEditor || null;
  const refresh = () => {
    updateStatusCounts(readEditorValue(form, textarea));
  };
  if (editor && typeof editor.on === "function") {
    editor.on("change", refresh);
  } else {
    textarea.addEventListener("input", refresh);
  }

  const modeField = getAssociatedField(form, "mode");
  const syntaxField = getAssociatedField(form, "syntax");
  const refreshSyntaxLabels = () => {
    updateStatusSyntax(syntaxField);
    const inline = document.querySelector("[data-status-syntax-inline]");
    if (inline && modeField) {
      const options = modeField.options;
      const selected = options && typeof modeField.selectedIndex === "number" ? options[modeField.selectedIndex] : null;
      const shortLabel = selected && selected.getAttribute ? selected.getAttribute("data-short-label") : "";
      inline.textContent = shortLabel || modeField.value || "auto";
    }
  };
  modeField?.addEventListener("change", refreshSyntaxLabels);
  syntaxField?.addEventListener("change", refreshSyntaxLabels);
}

function initializeDirtyIndicator(form) {
  const indicator = document.querySelector("[data-dirty-indicator]");
  if (!indicator) {
    return;
  }
  const fields = [];
  for (const field of document.querySelectorAll("input, select, textarea")) {
    const associated = field.form === form;
    const contained = typeof form.contains === "function" && form.contains(field);
    if (!associated && !contained) {
      continue;
    }
    if (field.type === "hidden" || field.type === "submit" || field.type === "button") {
      continue;
    }
    fields.push(field);
  }
  const textarea = form.querySelector(".editor-source");
  const snapshot = () => {
    const values = fields.map((field) => {
      if (field.type === "checkbox" || field.type === "radio") {
        return field.checked ? "1" : "0";
      }
      return String(field.value ?? "");
    });
    if (textarea) {
      values.push(readEditorValue(form, textarea));
    }
    return values.join("\u0000");
  };
  let cleanState = snapshot();
  const update = () => {
    const dirty = snapshot() !== cleanState;
    indicator.textContent = dirty
      ? (indicator.getAttribute("data-dirty-text") || UI_MESSAGES.editorDirty || "unsaved changes")
      : (indicator.getAttribute("data-clean-text") || UI_MESSAGES.editorClean || "no changes");
  };
  const editor = form._rivuletEditor || null;
  if (editor && typeof editor.on === "function") {
    editor.on("change", update);
  }
  textarea?.addEventListener("input", update);
  for (const field of fields) {
    field.addEventListener("input", update);
    field.addEventListener("change", update);
  }
  form.addEventListener("reset", () => {
    window.setTimeout(() => {
      cleanState = snapshot();
      update();
    }, 0);
  });
}

function initializePublishWorkbench(form) {
  const mobileQuery = window.matchMedia("(max-width: 760px)");
  const panelToggles = [...document.querySelectorAll("[data-panel-toggle]")];
  const sheetClose = document.querySelector("[data-sheet-close]");
  let sheetOpen = false;

  const isMobile = () => Boolean(mobileQuery.matches);

  const syncPanelState = () => {
    const collapsed = form.classList.contains("is-collapsed");
    const expanded = isMobile() ? sheetOpen : !collapsed;
    for (const toggle of panelToggles) {
      toggle.setAttribute("aria-expanded", expanded ? "true" : "false");
    }
    document.body.classList.toggle("sheet-open", isMobile() && sheetOpen);
  };

  const closeSheet = () => {
    sheetOpen = false;
    document.body.classList.remove("sheet-open");
    syncPanelState();
  };

  const togglePanel = () => {
    if (isMobile()) {
      sheetOpen = !sheetOpen;
      syncPanelState();
      return;
    }
    const nextCollapsed = !form.classList.contains("is-collapsed");
    form.classList.toggle("is-collapsed", nextCollapsed);
    try {
      localStorage.setItem(PUBLISH_PANEL_KEY, nextCollapsed ? "collapsed" : "expanded");
    } catch {
      // Storage may be unavailable in private mode.
    }
    syncPanelState();
  };

  if (!isMobile()) {
    try {
      if (localStorage.getItem(PUBLISH_PANEL_KEY) !== "expanded") {
        form.classList.add("is-collapsed");
      }
    } catch {
      form.classList.add("is-collapsed");
    }
  }
  syncPanelState();

  for (const toggle of panelToggles) {
    toggle.addEventListener("click", () => togglePanel());
  }
  sheetClose?.addEventListener("click", () => closeSheet());
  if (typeof mobileQuery.addEventListener === "function") {
    mobileQuery.addEventListener("change", () => {
      if (!isMobile()) {
        sheetOpen = false;
        document.body.classList.remove("sheet-open");
      }
      syncPanelState();
    });
  }

  const titleInput = form.querySelector('input[name="title"]');
  const tagsInput = form.querySelector('input[name="tags"]');
  const modeField = getAssociatedField(form, "mode");
  const syntaxField = getAssociatedField(form, "syntax");
  const visibilityRadios = [...form.querySelectorAll('input[name="visibility"]')];
  const expiresField = getAssociatedField(form, "expires");
  const burnToggle = form.querySelector("[data-burn-toggle]");
  const encryptToggle = form.querySelector("[data-encrypt-toggle]");
  const modeButtons = [...form.querySelectorAll("[data-mode-option]")];
  const filenameNode = form.querySelector("[data-filename]");
  const quickType = document.querySelector("[data-quickbar-type]");
  const mobileLabel = document.querySelector("[data-mobile-panel-label]");
  const visibilityNode = document.querySelector("[data-quickbar-visibility]");
  const expiresNode = document.querySelector("[data-quickbar-expires]");
  const encryptNode = document.querySelector("[data-quickbar-encrypt]");
  const tagsNode = document.querySelector("[data-quickbar-tags]");
  const publishNote = document.querySelector("[data-publish-note]");
  const syntaxHint = document.querySelector("[data-syntax-hint]");

  const selectedOption = (select) => {
    if (!select || !select.options || typeof select.selectedIndex !== "number") {
      return null;
    }
    return select.options[select.selectedIndex] || null;
  };
  const optionLabel = (select, fallback) => {
    const option = selectedOption(select);
    const short = option && option.getAttribute ? option.getAttribute("data-short-label") : "";
    return short || (option && option.textContent ? option.textContent.trim() : "") || fallback || "";
  };

  const updateModeButtons = () => {
    const value = modeField?.value || "auto";
    for (const button of modeButtons) {
      const on = button.getAttribute("data-mode-option") === value;
      button.classList.toggle("is-on", on);
      button.setAttribute("aria-pressed", on ? "true" : "false");
    }
  };

  const syncVisibilityRows = () => {
    for (const radio of visibilityRadios) {
      const row = radio.closest(".radio-row");
      if (row) {
        row.classList.toggle("is-on", radio.checked);
      }
    }
  };

  const updateQuickbar = () => {
    const modeValue = modeField?.value || "auto";
    const activeModeButton = modeButtons.find((button) => button.getAttribute("data-mode-option") === modeValue);
    const modeLabel = activeModeButton ? activeModeButton.textContent.trim() : optionLabel(modeField, modeValue);
    if (quickType) {
      quickType.textContent = modeLabel;
    }
    if (mobileLabel) {
      const template = UI_MESSAGES.publishMobileLabel || UI_MESSAGES.publishPanel || "Publication · {type}";
      mobileLabel.textContent = formatMessage(template, { type: optionLabel(modeField, modeLabel) || modeLabel });
    }
    const selectedVisibility = visibilityRadios.find((radio) => radio.checked);
    const visibilityLabel = selectedVisibility
      ? (selectedVisibility.getAttribute("data-short-label") || selectedVisibility.value || "")
      : "";
    if (visibilityNode) {
      visibilityNode.textContent = visibilityLabel;
    }
    if (expiresNode && expiresField) {
      const expiresValue = expiresField.value || "never";
      expiresNode.textContent = expiresValue === "never"
        ? (UI_MESSAGES.chipNever || "never")
        : optionLabel(expiresField, expiresValue);
    }
    if (encryptNode) {
      encryptNode.textContent = encryptToggle?.checked
        ? (UI_MESSAGES.chipEncrypted || "encrypted")
        : (UI_MESSAGES.chipNoEncryption || "no encryption");
    }
    if (tagsNode) {
      const tagsValue = tagsInput ? tagsInput.value.trim() : "";
      tagsNode.textContent = tagsValue || UI_MESSAGES.chipNoTags || "no tags";
    }
    if (filenameNode) {
      const titleValue = titleInput ? titleInput.value.trim() : "";
      const base = titleValue || UI_MESSAGES.fileUntitled || "untitled";
      const mode = modeField?.value || "auto";
      const syntax = syntaxField?.value || "auto";
      const ext = (mode === "markdown" || syntax === "markdown") ? "md" : (mode === "link" ? "url" : "txt");
      filenameNode.textContent = `${base}.${ext}`;
    }
    if (publishNote && selectedVisibility) {
      const footerTemplate = publishNote.getAttribute("data-publish-footer") === "user"
        ? UI_MESSAGES.publishFooterUser
        : UI_MESSAGES.publishFooterGuest;
      if (footerTemplate) {
        publishNote.textContent = formatMessage(footerTemplate, { visibility: visibilityLabel });
      }
    }
    if (syntaxHint && syntaxField) {
      syntaxHint.textContent = syntaxField.value === "auto"
        ? (UI_MESSAGES.syntaxAuto || "detected automatically")
        : (UI_MESSAGES.syntaxManual || "selected manually");
    }
  };

  for (const button of modeButtons) {
    button.addEventListener("click", () => {
      const value = button.getAttribute("data-mode-option");
      if (!modeField || !value) {
        return;
      }
      if (modeField.value !== value) {
        modeField.value = value;
        dispatchFieldChange(modeField);
      }
      updateModeButtons();
      updateQuickbar();
    });
  }

  if (expiresField && expiresField.value !== "burn") {
    expiresField.dataset.previousExpires = expiresField.value || "never";
  }
  burnToggle?.addEventListener("change", () => {
    if (!expiresField) {
      return;
    }
    if (burnToggle.checked) {
      if (expiresField.value !== "burn") {
        if (expiresField.value) {
          expiresField.dataset.previousExpires = expiresField.value;
        }
        expiresField.value = "burn";
        dispatchFieldChange(expiresField);
      }
    } else if (expiresField.value === "burn") {
      expiresField.value = expiresField.dataset.previousExpires || "never";
      dispatchFieldChange(expiresField);
    }
    updateQuickbar();
  });
  expiresField?.addEventListener("change", () => {
    if (!burnToggle) {
      return;
    }
    const isBurn = expiresField.value === "burn";
    if (burnToggle.checked !== isBurn) {
      burnToggle.checked = isBurn;
    }
    if (!isBurn) {
      expiresField.dataset.previousExpires = expiresField.value || "never";
    }
    updateQuickbar();
  });

  form.addEventListener("change", () => {
    updateModeButtons();
    syncVisibilityRows();
    updateQuickbar();
  });
  form.addEventListener("input", updateQuickbar);
  titleInput?.addEventListener("input", updateQuickbar);
  tagsInput?.addEventListener("input", updateQuickbar);
  encryptToggle?.addEventListener("change", updateQuickbar);
  modeField?.addEventListener("change", () => {
    updateModeButtons();
    updateQuickbar();
  });
  syntaxField?.addEventListener("change", updateQuickbar);

  updateModeButtons();
  syncVisibilityRows();
  updateQuickbar();

  publishWorkbench = {
    togglePanel,
    closeSheet,
    isMobile,
  };
}

function setFullscreenMode(isOn) {
  const active = Boolean(isOn);
  document.body.classList.toggle("fullscreen-mode", active);
  for (const button of document.querySelectorAll("[data-fullscreen-toggle]")) {
    button.setAttribute("aria-pressed", active ? "true" : "false");
  }
}

function toggleFullscreen() {
  setFullscreenMode(!document.body.classList.contains("fullscreen-mode"));
}

function setQuietMode(isOn) {
  const active = Boolean(isOn);
  document.body.classList.toggle("quiet-mode", active);
  for (const button of document.querySelectorAll("[data-quiet-toggle]")) {
    button.setAttribute("aria-pressed", active ? "true" : "false");
  }
}

function toggleQuietMode() {
  setQuietMode(!document.body.classList.contains("quiet-mode"));
}

function getCommandItems() {
  if (!commandPalette) {
    return [];
  }
  return [...commandPalette.querySelectorAll("[data-command-item]")];
}

function getVisibleCommandItems() {
  return getCommandItems().filter((item) => !item.hidden);
}

function setCommandActive(index) {
  const items = getVisibleCommandItems();
  for (const item of getCommandItems()) {
    item.classList.remove("is-active");
  }
  if (items.length === 0) {
    commandActiveIndex = -1;
    return;
  }
  const safeIndex = ((index % items.length) + items.length) % items.length;
  commandActiveIndex = safeIndex;
  const active = items[safeIndex];
  active.classList.add("is-active");
  if (typeof active.scrollIntoView === "function") {
    active.scrollIntoView({ block: "nearest" });
  }
}

function filterCommandPalette() {
  if (!commandPalette) {
    return;
  }
  const input = commandPalette.querySelector("[data-command-input]");
  const query = input ? String(input.value || "").trim().toLowerCase() : "";
  let visibleCount = 0;
  for (const item of getCommandItems()) {
    const unavailable = item.getAttribute("data-command-unavailable") === "true";
    const label = String(item.getAttribute("data-command-label") || item.textContent || "").toLowerCase();
    const show = !unavailable && (!query || label.includes(query));
    item.hidden = !show;
    item.classList.remove("is-active");
    if (show) {
      visibleCount += 1;
    }
  }
  for (const group of commandPalette.querySelectorAll(".palette-group")) {
    group.hidden = Boolean(query);
  }
  const empty = commandPalette.querySelector("[data-command-empty]");
  if (empty) {
    empty.hidden = visibleCount > 0;
  }
  setCommandActive(0);
}

function setCommandPaletteOpen(isOpen) {
  if (!commandPalette) {
    return;
  }
  const wasOpen = commandPalette.getAttribute("data-open") === "true";
  setDrawerOpen(commandPalette, isOpen, "palette-open");
  if (isOpen) {
    const input = commandPalette.querySelector("[data-command-input]");
    if (input) {
      input.value = "";
    }
    filterCommandPalette();
    if (input && typeof input.focus === "function") {
      window.requestAnimationFrame(() => input.focus());
    }
  } else if (wasOpen) {
    for (const item of getCommandItems()) {
      item.classList.remove("is-active");
    }
    commandActiveIndex = -1;
  }
}

function runCommandAction(action) {
  if (action === "theme") {
    cycleTheme();
  } else if (action === "palette") {
    cyclePalette();
  } else if (action === "quiet") {
    toggleQuietMode();
  } else if (action === "fullscreen") {
    toggleFullscreen();
  } else if (action === "panel") {
    if (publishWorkbench) {
      publishWorkbench.togglePanel();
    }
  } else if (action === "share") {
    const shareButton = document.querySelector("[data-share-open]");
    if (shareButton) {
      populateShareDialog(shareButton);
      setShareDialogOpen(true);
    }
  }
}

function initializeCommandPalette() {
  if (!commandPalette) {
    return;
  }
  for (const button of document.querySelectorAll("[data-command-open]")) {
    button.addEventListener("click", () => setCommandPaletteOpen(true));
  }
  for (const button of document.querySelectorAll("[data-command-close]")) {
    button.addEventListener("click", () => setCommandPaletteOpen(false));
  }
  const input = commandPalette.querySelector("[data-command-input]");
  input?.addEventListener("input", filterCommandPalette);

  for (const item of getCommandItems()) {
    const action = item.getAttribute("data-command-action");
    if (action) {
      const available = action === "theme"
        || action === "palette"
        || (action === "quiet" && Boolean(document.querySelector("[data-quiet-toggle]")))
        || (action === "fullscreen" && Boolean(document.querySelector("[data-fullscreen-toggle]")))
        || (action === "panel" && Boolean(document.querySelector("[data-publish-panel]")))
        || (action === "share" && Boolean(document.querySelector("[data-share-open]")));
      if (!available) {
        item.hidden = true;
        item.setAttribute("data-command-unavailable", "true");
      }
      item.addEventListener("click", () => {
        if (item.getAttribute("data-command-unavailable") === "true") {
          return;
        }
        setCommandPaletteOpen(false);
        runCommandAction(action);
      });
    } else {
      item.addEventListener("click", () => setCommandPaletteOpen(false));
    }
  }
}

for (const button of document.querySelectorAll("[data-wrap-toggle]")) {
  button.addEventListener("click", () => {
    const card = button.closest(".code-card");
    const label = button.querySelector("[data-wrap-label]");
    if (!card) {
      return;
    }
    const wrapped = card.classList.toggle("is-wrap");
    button.setAttribute("aria-pressed", wrapped ? "true" : "false");
    if (label) {
      label.textContent = wrapped ? (UI_MESSAGES.wrapOn || "on") : (UI_MESSAGES.wrapOff || "off");
    }
  });
}

for (const button of document.querySelectorAll("[data-quiet-toggle]")) {
  button.addEventListener("click", () => toggleQuietMode());
}

for (const button of document.querySelectorAll("[data-fullscreen-toggle]")) {
  button.addEventListener("click", () => toggleFullscreen());
}

function decodeCopyPayload(node) {
  if (!node) {
    return "";
  }
  const raw = node.textContent || "";
  if (node.getAttribute("data-encoding") !== "base64") {
    return raw;
  }
  try {
    const binary = atob(raw.trim());
    const bytes = new Uint8Array(binary.length);
    for (let index = 0; index < binary.length; index += 1) {
      bytes[index] = binary.charCodeAt(index);
    }
    if (typeof TextDecoder !== "undefined") {
      return new TextDecoder().decode(bytes);
    }
    return binary;
  } catch {
    return "";
  }
}

for (const button of document.querySelectorAll("[data-copy-source]")) {
  copyButtonDefaultLabel(button);
  button.addEventListener("click", async () => {
    const encrypted = button.hasAttribute("data-copy-encrypted");
    let value = "";
    if (encrypted) {
      const plainNode = document.querySelector("[data-encrypted-plain]");
      if (plainNode && !plainNode.hidden) {
        value = plainNode.textContent || "";
      }
    } else {
      const payload = document.querySelector("[data-copy-payload]");
      value = decodeCopyPayload(payload);
    }
    if (!value) {
      showToast(UI_MESSAGES.copyUnavailable || "Decrypt the paste first to copy it");
      return;
    }
    const defaultLabel = copyButtonDefaultLabel(button);
    const copied = await copyTextToClipboard(value);
    setCopyButtonLabel(button, copied
      ? (UI_MESSAGES.copied || "Copied")
      : (UI_MESSAGES.copyFailed || "Copy failed"));
    button.classList.toggle("is-copy-error", !copied);
    if (copied) {
      showToast(UI_MESSAGES.copiedState || UI_MESSAGES.copied || "Copied");
    } else {
      showToast(UI_MESSAGES.copyFailed || "Copy failed");
    }
    window.setTimeout(() => {
      setCopyButtonLabel(button, defaultLabel);
      button.classList.remove("is-copy-error");
    }, 1400);
  });
}

document.addEventListener("keydown", (event) => {
  const primary = event.ctrlKey || event.metaKey;
  if (primary && !event.altKey && !event.shiftKey && (event.key === "k" || event.key === "K" || event.code === "KeyK")) {
    if (commandPalette) {
      event.preventDefault();
      setCommandPaletteOpen(commandPalette.getAttribute("data-open") !== "true");
    }
    return;
  }

  const paletteOpen = Boolean(commandPalette && commandPalette.getAttribute("data-open") === "true");
  if (paletteOpen) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (getVisibleCommandItems().length > 0) {
        setCommandActive(commandActiveIndex + 1);
      }
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      if (getVisibleCommandItems().length > 0) {
        setCommandActive(commandActiveIndex - 1);
      }
      return;
    }
    if (event.key === "Enter") {
      const visible = getVisibleCommandItems();
      const active = visible[commandActiveIndex] || visible[0];
      if (active) {
        event.preventDefault();
        active.click();
      }
      return;
    }
  }

  if (primary && !event.altKey && !event.shiftKey && (event.key === "." || event.code === "Period")) {
    if (publishWorkbench) {
      event.preventDefault();
      publishWorkbench.togglePanel();
    }
    return;
  }

  if (primary && !event.altKey && !event.shiftKey && event.key === "Enter") {
    const publishForm = document.querySelector("[data-publish-work]");
    if (publishForm && typeof publishForm.requestSubmit === "function") {
      event.preventDefault();
      publishForm.requestSubmit();
    }
    return;
  }

  if (!primary && !event.altKey && (event.key === "f" || event.key === "F") && !isTypingTarget(event.target)) {
    if (document.querySelector("[data-fullscreen-toggle]")) {
      event.preventDefault();
      toggleFullscreen();
    } else if (document.querySelector("[data-quiet-toggle]")) {
      event.preventDefault();
      toggleQuietMode();
    }
  }
});

const docCard = document.querySelector(".doc-card");
if (docCard) {
  const viewTitle = document.querySelector(".view-head h1");
  const firstHeading = docCard.querySelector(".markdown-body h1");
  if (viewTitle && firstHeading && viewTitle.textContent.trim() === firstHeading.textContent.trim()) {
    firstHeading.classList.add("is-title-duplicate");
  }
}

initializeModLabels();
for (const form of forms) {
  initializeEditorStatus(form);
  initializeDirtyIndicator(form);
  if (form.hasAttribute("data-publish-work")) {
    initializePublishWorkbench(form);
  }
}
initializeCommandPalette();

const ACCOUNT_INSPECTOR_KEY = "accountInspector";
const REVISION_DIFF_KEY = "revisionDiffMode";
let accountInspectorEnabled = false;
let accountInspectorSlug = "";

function isMobileAccountLayout() {
  try {
    return window.matchMedia("(max-width: 760px)").matches;
  } catch {
    return false;
  }
}

function openAccountFilters() {
  const sidebar = document.querySelector("[data-account-sidebar]");
  if (!sidebar) {
    return;
  }
  sidebar.classList.add("is-open");
  document.body.classList.add("filters-open");
}

function closeAccountFilters() {
  for (const sidebar of document.querySelectorAll("[data-account-sidebar]")) {
    sidebar.classList.remove("is-open");
  }
  document.body.classList.remove("filters-open");
}

function closeAccountMenus(except = null) {
  for (const menu of document.querySelectorAll(".menu.is-open")) {
    if (menu === except) {
      continue;
    }
    menu.classList.remove("is-open");
    const host = menu.parentElement;
    const toggle = host ? host.querySelector("[data-menu-toggle]") : null;
    if (toggle) {
      toggle.setAttribute("aria-expanded", "false");
    }
  }
}

function readInspectorData() {
  const root = document.querySelector("[data-account-layout]");
  if (!root) {
    return {};
  }
  try {
    const parsed = JSON.parse(root.dataset.inspectorData || "{}");
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

function renderAccountInspector(slug) {
  const inspector = document.querySelector("[data-inspector]");
  if (!inspector) {
    return;
  }
  const data = readInspectorData()[slug];
  const titleNode = inspector.querySelector("[data-inspector-title]");
  const slugNode = inspector.querySelector("[data-inspector-slug]");
  const previewNode = inspector.querySelector("[data-inspector-preview]");
  const metaNode = inspector.querySelector("[data-inspector-meta]");
  const stickersNode = inspector.querySelector("[data-inspector-stickers]");
  const openLink = inspector.querySelector("[data-inspector-open]");
  const editLink = inspector.querySelector("[data-inspector-edit]");
  const shareButton = inspector.querySelector("[data-inspector-share]");
  const rawLink = inspector.querySelector("[data-inspector-raw]");
  const pdfLink = inspector.querySelector("[data-inspector-pdf]");
  const historyLink = inspector.querySelector("[data-inspector-history]");
  const deleteForm = inspector.querySelector("[data-inspector-delete-form]");
  const emptyText = inspector.getAttribute("data-label-empty") || "";

  if (!data) {
    if (titleNode) {
      titleNode.textContent = inspector.getAttribute("aria-label") || "";
    }
    if (slugNode) {
      slugNode.textContent = "";
    }
    if (previewNode) {
      previewNode.replaceChildren();
      const empty = document.createElement("p");
      empty.className = "mini-note";
      empty.textContent = emptyText;
      previewNode.appendChild(empty);
    }
    if (metaNode) {
      metaNode.replaceChildren();
      metaNode.hidden = true;
    }
    if (stickersNode) {
      stickersNode.replaceChildren();
      stickersNode.hidden = true;
    }
    return;
  }

  if (titleNode) {
    titleNode.textContent = data.title || slug || "";
    titleNode.setAttribute("title", data.title || slug || "");
  }
  if (slugNode) {
    slugNode.textContent = data.slug ? `/${data.slug}` : "";
  }

  if (previewNode) {
    previewNode.replaceChildren();
    let sourceCard = null;
    for (const card of document.querySelectorAll(".account-card")) {
      if (card.dataset.slug === slug) {
        sourceCard = card;
        break;
      }
    }
    const sourcePreview = sourceCard ? sourceCard.querySelector(".acard-prev") : null;
    if (sourcePreview) {
      const clone = sourcePreview.cloneNode(true);
      clone.classList.add("inspector-preview-card");
      previewNode.appendChild(clone);
    } else {
      const empty = document.createElement("p");
      empty.className = "mini-note";
      empty.textContent = emptyText;
      previewNode.appendChild(empty);
    }
  }

  if (metaNode) {
    metaNode.replaceChildren();
    const rows = [
      [inspector.getAttribute("data-label-type") || "", [data.kindLabel, data.viewMode].filter(Boolean).join(" · ")],
      [inspector.getAttribute("data-label-edits") || "", String(data.revisions ?? 0)],
      [inspector.getAttribute("data-label-views") || "", String(data.views ?? 0)],
      [inspector.getAttribute("data-label-access") || "", data.visibility || ""],
      [inspector.getAttribute("data-label-updated") || "", data.updated || ""],
      [inspector.getAttribute("data-label-created") || "", data.created || ""],
    ];
    for (const [label, value] of rows) {
      const dl = document.createElement("dl");
      const dt = document.createElement("dt");
      dt.textContent = label;
      const dd = document.createElement("dd");
      dd.textContent = value;
      dd.setAttribute("title", value);
      dl.append(dt, dd);
      metaNode.appendChild(dl);
    }
    metaNode.hidden = false;
  }

  if (stickersNode) {
    stickersNode.replaceChildren();
    const stickers = Array.isArray(data.stickers) ? data.stickers : [];
    stickersNode.hidden = stickers.length === 0;
    if (stickers.length > 0) {
      const label = document.createElement("span");
      label.className = "lbl";
      label.textContent = inspector.getAttribute("data-label-stickers") || "";
      stickersNode.appendChild(label);
      for (const text of stickers) {
        const item = document.createElement("div");
        item.className = "st";
        item.textContent = String(text);
        stickersNode.appendChild(item);
      }
    }
  }

  if (openLink) {
    openLink.setAttribute("href", data.openUrl || "#");
    if (data.isExternal) {
      openLink.setAttribute("target", "_blank");
      openLink.setAttribute("rel", "noreferrer");
    } else {
      openLink.removeAttribute("target");
      openLink.removeAttribute("rel");
    }
  }
  if (editLink) {
    editLink.setAttribute("href", data.editUrl || "#");
  }
  if (rawLink) {
    rawLink.setAttribute("href", data.rawUrl || "#");
  }
  if (pdfLink) {
    pdfLink.setAttribute("href", data.pdfUrl || "#");
  }
  if (historyLink) {
    historyLink.setAttribute("href", data.changesUrl || "#");
  }
  if (shareButton && data.share) {
    const shareAttrs = [
      ["title", "data-share-title"],
      ["slug", "data-share-slug"],
      ["publicUrl", "data-share-public-url"],
      ["rawUrl", "data-share-raw-url"],
      ["pdfUrl", "data-share-pdf-url"],
      ["editUrl", "data-share-edit-url"],
      ["hasRaw", "data-share-has-raw"],
      ["hasPdf", "data-share-has-pdf"],
      ["hasEdit", "data-share-has-edit"],
      ["encrypted", "data-share-encrypted"],
      ["sub", "data-share-sub"],
    ];
    for (const [key, attr] of shareAttrs) {
      if (data.share[key] !== undefined) {
        shareButton.setAttribute(attr, String(data.share[key]));
      }
    }
  }
  if (deleteForm) {
    deleteForm.setAttribute("action", `/account/delete/${data.slug}`);
    deleteForm.setAttribute("data-delete-label", data.title || data.slug || "");
  }
}

function selectAccountInspectorRow(slug, { focus = false } = {}) {
  accountInspectorSlug = slug || "";
  let selectedRow = null;
  for (const row of document.querySelectorAll(".acc-row[data-slug]")) {
    const isSelected = row.dataset.slug === accountInspectorSlug;
    row.classList.toggle("is-sel", isSelected);
    row.setAttribute("aria-selected", isSelected ? "true" : "false");
    if (isSelected) {
      selectedRow = row;
    }
  }
  renderAccountInspector(accountInspectorSlug);
  if (focus && selectedRow && typeof selectedRow.focus === "function") {
    selectedRow.focus();
  }
}

function setAccountInspectorEnabled(enabled, { persist = true, switchView = false, focusRow = false } = {}) {
  const toggle = document.querySelector("[data-inspector-toggle]");
  const inspector = document.querySelector("[data-inspector]");
  const grid = document.querySelector(".acc-grid");
  if (!toggle || !inspector || !grid) {
    return;
  }
  accountInspectorEnabled = Boolean(enabled);
  if (persist) {
    try {
      localStorage.setItem(ACCOUNT_INSPECTOR_KEY, accountInspectorEnabled ? "1" : "0");
    } catch {
      // Storage can be unavailable; the toggle still works for this page view.
    }
  }
  if (accountInspectorEnabled && switchView && accountShell && accountShell.dataset.accountView !== "compact") {
    setAccountView("compact");
    try {
      localStorage.setItem(getAccountViewStorageKey(), "compact");
    } catch {
      // Ignore storage failures.
    }
  }
  toggle.setAttribute("aria-pressed", accountInspectorEnabled ? "true" : "false");
  toggle.classList.toggle("is-on", accountInspectorEnabled);
  grid.classList.toggle("with-inspector", accountInspectorEnabled);
  if (!accountInspectorEnabled) {
    return;
  }
  const rows = [...document.querySelectorAll(".acc-row[data-slug]")];
  if (!accountInspectorSlug || !rows.some((row) => row.dataset.slug === accountInspectorSlug)) {
    const first = rows[0];
    if (first) {
      selectAccountInspectorRow(first.dataset.slug || "", { focus: focusRow });
      return;
    }
  }
  renderAccountInspector(accountInspectorSlug);
  if (focusRow) {
    const current = rows.find((row) => row.dataset.slug === accountInspectorSlug);
    if (current && typeof current.focus === "function") {
      current.focus();
    }
  }
}

function initializeAccountWorkbench() {
  if (!document.querySelector("[data-account-layout]")) {
    return;
  }

  for (const button of document.querySelectorAll("[data-account-view-toggle]")) {
    button.addEventListener("click", () => {
      const nextView = normalizeAccountViewPreference(button.dataset.view || "cards");
      try {
        localStorage.setItem(getAccountViewStorageKey(), nextView);
      } catch {
        // Ignore storage failures.
      }
      setAccountView(nextView);
      if (nextView !== "compact" && accountInspectorEnabled) {
        setAccountInspectorEnabled(false, { persist: true });
      }
    });
  }

  for (const button of document.querySelectorAll("[data-account-sidebar-toggle]")) {
    button.addEventListener("click", () => {
      if (isMobileAccountLayout()) {
        closeAccountFilters();
        return;
      }
      try {
        localStorage.setItem(ACCOUNT_SIDEBAR_KEY, "true");
      } catch {
        // Ignore storage failures.
      }
      setAccountSidebarCollapsed(true);
    });
  }

  for (const button of document.querySelectorAll("[data-account-sidebar-show]")) {
    button.addEventListener("click", () => {
      if (isMobileAccountLayout()) {
        openAccountFilters();
        return;
      }
      try {
        localStorage.setItem(ACCOUNT_SIDEBAR_KEY, "false");
      } catch {
        // Ignore storage failures.
      }
      setAccountSidebarCollapsed(false);
    });
  }

  for (const button of document.querySelectorAll("[data-account-sidebar-close]")) {
    button.addEventListener("click", closeAccountFilters);
  }

  for (const form of document.querySelectorAll("[data-account-sort-form]")) {
    const select = form.querySelector("[data-account-sort]");
    if (!select) {
      continue;
    }
    select.addEventListener("change", () => {
      if (typeof form.requestSubmit === "function") {
        form.requestSubmit();
      } else if (typeof form.submit === "function") {
        form.submit();
      }
    });
  }

  for (const button of document.querySelectorAll("[data-menu-toggle]")) {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      const host = button.parentElement;
      const menu = host ? host.querySelector("[data-menu]") : null;
      if (!menu) {
        return;
      }
      const willOpen = !menu.classList.contains("is-open");
      closeAccountMenus(menu);
      menu.classList.toggle("is-open", willOpen);
      button.setAttribute("aria-expanded", willOpen ? "true" : "false");
    });
  }

  for (const menu of document.querySelectorAll("[data-menu]")) {
    menu.addEventListener("click", (event) => {
      const target = event.target;
      if (target && typeof target.closest === "function" && target.closest("a, button")) {
        window.setTimeout(() => closeAccountMenus(), 0);
      }
    });
  }

  document.addEventListener("click", (event) => {
    const target = event.target;
    if (target && typeof target.closest === "function" && target.closest("[data-menu]")) {
      return;
    }
    closeAccountMenus();
  });

  for (const row of document.querySelectorAll(".acc-row[data-slug]")) {
    row.addEventListener("click", (event) => {
      const target = event.target;
      if (target && typeof target.closest === "function" && target.closest("a, button, input, label, form")) {
        return;
      }
      selectAccountInspectorRow(row.dataset.slug || "");
    });
    row.addEventListener("keydown", (event) => {
      if (event.target !== row) {
        return;
      }
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const rows = [...document.querySelectorAll(".acc-row[data-slug]")];
        const index = rows.indexOf(row);
        const next = rows[index + (event.key === "ArrowDown" ? 1 : -1)];
        if (next) {
          selectAccountInspectorRow(next.dataset.slug || "", { focus: true });
        }
        return;
      }
      if (event.key === "Enter") {
        event.preventDefault();
        selectAccountInspectorRow(row.dataset.slug || "");
        const primary = row.querySelector(".cactions .btn.soft");
        if (primary && typeof primary.click === "function") {
          primary.click();
        }
        return;
      }
      if (event.key === " ") {
        event.preventDefault();
        selectAccountInspectorRow(row.dataset.slug || "");
      }
    });
  }

  const inspectorToggle = document.querySelector("[data-inspector-toggle]");
  if (inspectorToggle) {
    inspectorToggle.addEventListener("click", () => {
      setAccountInspectorEnabled(!accountInspectorEnabled, { persist: true, switchView: true, focusRow: true });
    });
  }

  const inspectorShare = document.querySelector("[data-inspector-share]");
  if (inspectorShare) {
    inspectorShare.addEventListener("click", () => {
      populateShareDialog(inspectorShare);
      setShareDialogOpen(true);
    });
  }

  let storedInspector = "0";
  try {
    storedInspector = localStorage.getItem(ACCOUNT_INSPECTOR_KEY) || "0";
  } catch {
    storedInspector = "0";
  }
  if (storedInspector === "1" && document.querySelector("[data-inspector]")) {
    setAccountInspectorEnabled(true, { persist: false, switchView: true });
  } else if (document.querySelector("[data-inspector]")) {
    renderAccountInspector("");
  }

  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented) {
      return;
    }
    if (event.key === "Escape") {
      if (document.body.classList.contains("filters-open")) {
        closeAccountFilters();
      }
      closeAccountMenus();
      return;
    }
    if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) {
      return;
    }
    if (isTypingTarget(event.target)) {
      return;
    }
    const palette = document.querySelector("[data-command-palette]");
    if (palette && palette.getAttribute("data-open") === "true") {
      return;
    }
    const search = document.querySelector("[data-account-search]");
    if (!search) {
      return;
    }
    event.preventDefault();
    search.focus();
    if (typeof search.select === "function") {
      search.select();
    }
  });
}

function decodeRevisionDiffPayload(value) {
  const binary = atob(String(value || ""));
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) {
    bytes[index] = binary.charCodeAt(index);
  }
  return JSON.parse(new TextDecoder().decode(bytes));
}

function createSplitDiffCell(kind, lineNumber, marker, text) {
  const cell = document.createElement("div");
  cell.className = kind ? `dcell ${kind}` : "dcell";
  const ln = document.createElement("span");
  ln.className = "dln";
  ln.textContent = lineNumber == null ? "" : String(lineNumber);
  const txt = document.createElement("span");
  txt.className = "dtxt";
  const mk = document.createElement("span");
  mk.className = "dmk";
  mk.textContent = marker;
  const body = document.createElement("span");
  body.textContent = text || "";
  txt.append(mk, body);
  cell.append(ln, txt);
  return cell;
}

function createSplitDiffRow(row) {
  const line = document.createElement("div");
  line.className = "diff-row";
  if (row.k === "ctx") {
    line.append(
      createSplitDiffCell("", row.o, " ", row.t),
      createSplitDiffCell("", row.n, " ", row.t),
    );
  } else if (row.k === "del") {
    line.append(
      createSplitDiffCell("del", row.o, "−", row.t),
      createSplitDiffCell("empty", null, "", ""),
    );
  } else {
    line.append(
      createSplitDiffCell("empty", null, "", ""),
      createSplitDiffCell("add", row.n, "+", row.t),
    );
  }
  return line;
}

function createInlineDiffLine(row) {
  const line = document.createElement("div");
  const kind = row.k === "ctx" ? "ctx" : row.k;
  line.className = `dline ${kind}`;
  const oldNo = document.createElement("span");
  oldNo.className = "lno";
  oldNo.textContent = row.k === "add" || row.o == null ? "" : String(row.o);
  const newNo = document.createElement("span");
  newNo.className = "lno";
  newNo.textContent = row.k === "del" || row.n == null ? "" : String(row.n);
  const mk = document.createElement("span");
  mk.className = "mk";
  mk.textContent = row.k === "del" ? "−" : (row.k === "add" ? "+" : " ");
  const text = document.createElement("span");
  text.className = "dt";
  text.textContent = row.t || "";
  line.append(oldNo, newNo, mk, text);
  return line;
}

function createDiffSeparator(row, renderHidden) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "diff-sep";
  button.setAttribute("aria-expanded", "false");
  button.textContent = formatMessage(
    UI_MESSAGES.unchangedLines || "··· {count} unchanged lines ({from}–{to}) ···",
    { count: row.c, from: row.from, to: row.to },
  );
  button.addEventListener("click", () => {
    const hidden = Array.isArray(row.h) ? row.h : [];
    const fragment = document.createDocumentFragment();
    for (const item of hidden) {
      fragment.appendChild(renderHidden(item));
    }
    button.replaceWith(fragment);
  });
  return button;
}

function readStoredRevisionDiffMode() {
  try {
    return localStorage.getItem(REVISION_DIFF_KEY) === "inline" ? "inline" : "split";
  } catch {
    return "split";
  }
}

function applyRevisionDiffMode(mode) {
  const diffRoot = document.querySelector("[data-rev-diff]");
  if (!diffRoot) {
    return;
  }
  const normalized = mode === "inline" ? "inline" : "split";
  diffRoot.classList.toggle("is-inline", normalized === "inline");
  for (const button of document.querySelectorAll("[data-diff-toggle]")) {
    const isActive = button.dataset.diffToggle === normalized;
    button.classList.toggle("is-on", isActive);
    button.setAttribute("aria-pressed", isActive ? "true" : "false");
  }
}

function renderRevisionDiff() {
  const diffRoot = document.querySelector("[data-rev-diff]");
  if (!diffRoot) {
    return;
  }
  const splitNode = diffRoot.querySelector("[data-diff-split]");
  const inlineNode = diffRoot.querySelector("[data-diff-inline]");
  if (!splitNode || !inlineNode) {
    return;
  }
  let payload = null;
  try {
    payload = decodeRevisionDiffPayload(diffRoot.dataset.diffPayload);
  } catch {
    payload = null;
  }
  if (!payload || !Array.isArray(payload.rows)) {
    return;
  }
  const splitFragment = document.createDocumentFragment();
  const inlineFragment = document.createDocumentFragment();
  for (const row of payload.rows) {
    if (!row || typeof row !== "object") {
      continue;
    }
    if (row.k === "sep") {
      splitFragment.appendChild(createDiffSeparator(row, createSplitDiffRow));
      inlineFragment.appendChild(createDiffSeparator(row, createInlineDiffLine));
    } else if (row.k === "ctx" || row.k === "del" || row.k === "add") {
      splitFragment.appendChild(createSplitDiffRow(row));
      inlineFragment.appendChild(createInlineDiffLine(row));
    }
  }
  splitNode.replaceChildren(splitFragment);
  inlineNode.replaceChildren(inlineFragment);
}

function initializeRevisionWorkbench() {
  const diffRoot = document.querySelector("[data-rev-diff]");
  if (!diffRoot) {
    return;
  }
  renderRevisionDiff();
  applyRevisionDiffMode(readStoredRevisionDiffMode());
  for (const button of document.querySelectorAll("[data-diff-toggle]")) {
    button.addEventListener("click", () => {
      const mode = button.dataset.diffToggle === "inline" ? "inline" : "split";
      applyRevisionDiffMode(mode);
      try {
        localStorage.setItem(REVISION_DIFF_KEY, mode);
      } catch {
        // Ignore storage failures.
      }
    });
  }
  for (const item of document.querySelectorAll("[data-rev-url]")) {
    const go = () => {
      const url = item.dataset.revUrl;
      if (url) {
        window.location.href = url;
      }
    };
    item.addEventListener("click", (event) => {
      const target = event.target;
      if (target && typeof target.closest === "function" && target.closest("a")) {
        return;
      }
      go();
    });
    item.addEventListener("keydown", (event) => {
      if (event.target !== item) {
        return;
      }
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        go();
        return;
      }
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const items = [...document.querySelectorAll("[data-rev-url]")];
        const index = items.indexOf(item);
        const next = items[index + (event.key === "ArrowDown" ? 1 : -1)];
        if (next && typeof next.focus === "function") {
          next.focus();
        }
      }
    });
  }
  const targetSelect = document.querySelector("[data-rev-target-select]");
  if (targetSelect) {
    targetSelect.addEventListener("change", () => {
      const option = targetSelect.options[targetSelect.selectedIndex];
      const url = option ? option.getAttribute("data-url") : "";
      if (url) {
        window.location.href = url;
      }
    });
  }
}

initializeAccountWorkbench();
initializeRevisionWorkbench();

// --- Zero-knowledge encrypted pastes ---------------------------------------
const ENCRYPTION_UI_MESSAGES = typeof UI_MESSAGES !== "undefined" ? UI_MESSAGES : ((typeof window !== "undefined" && window.RIVULET_UI) || {});
// The AES-GCM key never leaves the browser: it travels only in the URL
// fragment (#key=...), which is not sent to the server. Keys remembered for
// convenience in sessionStorage are scoped to one paste slug and cleared
// after use, so a key for one paste is never reused for another.
const ENC_KEY_PREFIX = "rivulet-enc-key:";
const ENC_PENDING_KEY = `${ENC_KEY_PREFIX}pending`;
const ENC_SLUG_KEY_PREFIX = `${ENC_KEY_PREFIX}paste:`;
const REVEAL_KEY_STORAGE = "rivulet-reveal-key";

const revealForm = document.querySelector("[data-reveal-form]");
if (revealForm) {
  revealForm.addEventListener("submit", () => {
    const match = window.location.hash.match(/key=([A-Za-z0-9_-]+)/);
    const slug = revealForm.getAttribute("data-reveal-slug");
    if (!match || !slug) {
      return;
    }
    try {
      sessionStorage.setItem(REVEAL_KEY_STORAGE, JSON.stringify({ slug, key: match[1] }));
    } catch (error) {
      console.error("Could not preserve reveal key", error);
    }
  });
}

function readSessionValue(name) {
  try {
    return sessionStorage.getItem(name);
  } catch {
    return null;
  }
}

function writeSessionValue(name, value) {
  try {
    sessionStorage.setItem(name, value);
    return true;
  } catch {
    // sessionStorage may be unavailable; the key then lives only in the URL fragment.
    return false;
  }
}

function removeSessionValue(name) {
  try {
    sessionStorage.removeItem(name);
  } catch {
    // Ignore storage errors.
  }
}

function encryptionKeyForSlug(slug) {
  return slug ? readSessionValue(`${ENC_SLUG_KEY_PREFIX}${slug}`) : null;
}

function rememberEncryptionKeyForSlug(slug, key) {
  if (slug && key) {
    writeSessionValue(`${ENC_SLUG_KEY_PREFIX}${slug}`, key);
  }
}

function rememberPendingEncryptionKey(key) {
  return key ? writeSessionValue(ENC_PENDING_KEY, key) : false;
}

function clearPendingEncryptionKey() {
  removeSessionValue(ENC_PENDING_KEY);
}

function clearEncryptionSession(keepSlug = null) {
  try {
    const keepName = keepSlug ? `${ENC_SLUG_KEY_PREFIX}${keepSlug}` : null;
    const stale = [];
    for (let i = 0; i < sessionStorage.length; i += 1) {
      const name = sessionStorage.key(i);
      if (name && name.startsWith(ENC_KEY_PREFIX) && name !== keepName) {
        stale.push(name);
      }
    }
    for (const name of stale) {
      sessionStorage.removeItem(name);
    }
  } catch {
    // Ignore storage errors.
  }
}

// Older builds stored a single global key; drop it so it can never be reused.
removeSessionValue("rivulet-enc-key");

function bufToBase64(buf) {
  const bytes = new Uint8Array(buf);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

function base64ToBytes(value) {
  const binary = atob(value);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}

function base64UrlEncode(buf) {
  return bufToBase64(buf).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function base64UrlToBytes(value) {
  let b64 = value.replace(/-/g, "+").replace(/_/g, "/");
  while (b64.length % 4) {
    b64 += "=";
  }
  return base64ToBytes(b64);
}

function takeStoredRevealKey() {
  let raw = null;
  try {
    raw = sessionStorage.getItem(REVEAL_KEY_STORAGE);
    if (raw) {
      sessionStorage.removeItem(REVEAL_KEY_STORAGE);
    }
  } catch (error) {
    return null;
  }
  if (!raw) {
    return null;
  }
  try {
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed.slug !== "string" || typeof parsed.key !== "string") {
      return null;
    }
    if (window.location.pathname !== `/${parsed.slug}`) {
      return null;
    }
    return parsed.key;
  } catch (error) {
    return null;
  }
}

function readEncryptionKeyFromHash() {
  const match = window.location.hash.match(/key=([A-Za-z0-9_-]+)/);
  if (match) {
    return match[1];
  }
  const stored = takeStoredRevealKey();
  if (stored) {
    history.replaceState(null, "", window.location.pathname + window.location.search + `#key=${stored}`);
    return stored;
  }
  return null;
}

function importAesKey(rawBytes) {
  return crypto.subtle.importKey("raw", rawBytes, "AES-GCM", true, ["encrypt", "decrypt"]);
}

async function encryptToPayload(plaintext, key) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const cipher = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, new TextEncoder().encode(plaintext));
  const packed = new Uint8Array(iv.length + cipher.byteLength);
  packed.set(iv, 0);
  packed.set(new Uint8Array(cipher), iv.length);
  return bufToBase64(packed.buffer);
}

async function decryptFromPayload(payloadB64, keyB64Url) {
  const packed = base64ToBytes(payloadB64.trim());
  const iv = packed.slice(0, 12);
  const data = packed.slice(12);
  const key = await importAesKey(base64UrlToBytes(keyB64Url));
  const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv }, key, data);
  return new TextDecoder().decode(plain);
}

for (const form of forms) {
  const encryptToggle = form.querySelector("[data-encrypt-toggle]");
  if (!encryptToggle || form.dataset.encrypted === "true") {
    continue;
  }
  const textarea = form.querySelector(".editor-source");
  if (!textarea) {
    continue;
  }

  let encryptedReady = false;
  let submitting = false;
  form.addEventListener("submit", (event) => {
    if (encryptedReady) {
      return;
    }
    if (submitting) {
      event.preventDefault();
      return;
    }
    const wantEncrypt = encryptToggle.checked && !encryptToggle.disabled;
    if (!wantEncrypt) {
      clearPendingEncryptionKey();
      return;
    }
    if (!window.crypto || !window.crypto.subtle) {
      event.preventDefault();
      window.alert(ENCRYPTION_UI_MESSAGES.encryptionSecureContext || "Encryption requires a secure context (HTTPS or localhost).");
      return;
    }

    event.preventDefault();
    submitting = true;
    (async () => {
      const editor = form._rivuletEditor;
      const plaintext = editor && typeof editor.getValue === "function" ? editor.getValue() : textarea.value;
      const key = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, true, ["encrypt", "decrypt"]);
      const keyB64Url = base64UrlEncode(await crypto.subtle.exportKey("raw", key));
      const ciphertext = await encryptToPayload(plaintext, key);
      if (!rememberPendingEncryptionKey(keyB64Url)) {
        throw new Error(ENCRYPTION_UI_MESSAGES.encryptKeyStoreFailed || "Encryption key could not be stored.");
      }
      textarea.value = ciphertext;
      if (!form.querySelector('input[name="encrypted"]')) {
        const hidden = document.createElement("input");
        hidden.type = "hidden";
        hidden.name = "encrypted";
        hidden.value = "true";
        form.appendChild(hidden);
      }
      encryptedReady = true;
      // CodeMirror monkey-patches form.submit() to re-save the editor's
      // plaintext into the textarea; call the native submit to keep the
      // ciphertext we just wrote there.
      HTMLFormElement.prototype.submit.call(form);
    })().catch((error) => {
      console.error("Encryption failed", error);
      submitting = false;
      window.alert(ENCRYPTION_UI_MESSAGES.encryptionFailed || "Encryption failed - the paste was not sent.");
    });
  });
}

const encryptedView = document.querySelector("[data-encrypted-view]");
if (encryptedView) {
  const payloadNode = encryptedView.querySelector("[data-encrypted-payload]");
  const statusNode = encryptedView.querySelector("[data-encrypted-status]");
  const outputNode = encryptedView.querySelector("[data-encrypted-plain]");
  const keyB64Url = readEncryptionKeyFromHash();
  if (!keyB64Url) {
    statusNode.textContent = encryptedView.dataset.missingKeyText || ENCRYPTION_UI_MESSAGES.missingKeyView || "This paste is encrypted. Open it with the full link that includes the #key= fragment - without it the content cannot be decrypted.";
  } else {
    decryptFromPayload(payloadNode.textContent, keyB64Url)
      .then((plain) => {
        outputNode.textContent = plain;
        outputNode.hidden = false;
        statusNode.hidden = true;
      })
      .catch(() => {
        statusNode.textContent = encryptedView.dataset.badKeyText || ENCRYPTION_UI_MESSAGES.badKey || "Decryption failed - the key in the link does not match this paste.";
      });
  }
}

const encryptedEditForm = document.querySelector('form[data-encrypted="true"]');
if (encryptedEditForm) {
  const textarea = encryptedEditForm.querySelector(".editor-source");
  const statusNode = document.querySelector("[data-encrypted-edit-status]");
  const saveButtons = [...document.querySelectorAll("[data-encrypted-save]")];
  const slug = encryptedEditForm.dataset.pasteSlug || "";
  const decryptingText = statusNode?.dataset.decryptingText || ENCRYPTION_UI_MESSAGES.decrypting || "Decrypting...";
  const missingKeyText = statusNode?.dataset.missingKeyText || ENCRYPTION_UI_MESSAGES.missingKeyEdit || "Missing #key= fragment - open the edit link that contains the encryption key to edit this paste.";
  const badKeyText = statusNode?.dataset.badKeyText || ENCRYPTION_UI_MESSAGES.badKey || "Decryption failed - the key in the link does not match this paste.";
  const pendingText = statusNode?.dataset.pendingText || ENCRYPTION_UI_MESSAGES.pendingSave || "Wait until the encrypted paste is decrypted before saving.";
  const encryptFailedText = statusNode?.dataset.encryptFailedText || ENCRYPTION_UI_MESSAGES.encryptionFailed || "Encryption failed - the paste was not sent.";

  let decryptState = "pending";
  let decryptKey = null;
  let decryptKeyB64Url = null;
  let encryptedReady = false;
  let submitting = false;

  const setStatus = (message) => {
    if (!statusNode) {
      return;
    }
    statusNode.textContent = message || "";
    statusNode.hidden = !message;
  };
  const setLocked = (locked) => {
    if (textarea) {
      textarea.readOnly = locked;
    }
    for (const button of saveButtons) {
      button.disabled = locked;
    }
  };

  setLocked(true);
  const keyB64Url = readEncryptionKeyFromHash() || encryptionKeyForSlug(slug);
  if (!keyB64Url) {
    decryptState = "missing";
    setLocked(true);
    setStatus(missingKeyText);
    window.alert(missingKeyText);
  } else if (textarea) {
    setStatus(decryptingText);
    decryptFromPayload(textarea.value, keyB64Url)
      .then(async (plain) => {
        decryptKey = await importAesKey(base64UrlToBytes(keyB64Url));
        decryptKeyB64Url = keyB64Url;
        textarea.value = plain;
        decryptState = "decrypted";
        rememberEncryptionKeyForSlug(slug, keyB64Url);
        setLocked(false);
        setStatus("");
      })
      .catch(() => {
        decryptState = "failed";
        setLocked(true);
        setStatus(badKeyText);
        window.alert(badKeyText);
      });
  } else {
    decryptState = "failed";
    setLocked(true);
    setStatus(badKeyText);
  }

  encryptedEditForm.addEventListener("submit", (event) => {
    if (encryptedReady) {
      return;
    }
    event.preventDefault();
    if (decryptState !== "decrypted" || !decryptKey || !textarea) {
      const message = decryptState === "missing" ? missingKeyText : decryptState === "failed" ? badKeyText : pendingText;
      setStatus(message);
      if (decryptState !== "pending") {
        window.alert(message);
      }
      return;
    }
    if (submitting) {
      return;
    }
    submitting = true;
    (async () => {
      const plaintext = textarea.value;
      const ciphertext = await encryptToPayload(plaintext, decryptKey);
      textarea.value = ciphertext;
      if (!encryptedEditForm.querySelector('input[name="encrypted"]')) {
        const hidden = document.createElement("input");
        hidden.type = "hidden";
        hidden.name = "encrypted";
        hidden.value = "true";
        encryptedEditForm.appendChild(hidden);
      }
      rememberPendingEncryptionKey(decryptKeyB64Url);
      rememberEncryptionKeyForSlug(slug, decryptKeyB64Url);
      const keyFragment = `#key=${decryptKeyB64Url}`;
      window.location.hash = keyFragment;
      const baseAction = (encryptedEditForm.getAttribute("action") || "").split("#")[0];
      encryptedEditForm.setAttribute("action", `${baseAction}${keyFragment}`);
      encryptedReady = true;
      HTMLFormElement.prototype.submit.call(encryptedEditForm);
    })().catch((error) => {
      console.error("Encryption failed", error);
      submitting = false;
      setStatus(encryptFailedText);
      window.alert(encryptFailedText);
    });
  });
}

const successEncrypted = document.querySelector("[data-success-encrypted]");
if (successEncrypted) {
  const slug = successEncrypted.dataset.successSlug || "";
  const payloadNode = successEncrypted.querySelector("[data-encrypted-payload]");
  const ciphertext = payloadNode ? payloadNode.textContent.trim() : "";
  (async () => {
    const verify = async (candidate) => {
      if (!candidate || !ciphertext) {
        return false;
      }
      try {
        await decryptFromPayload(ciphertext, candidate);
        return true;
      } catch {
        return false;
      }
    };
    let keyB64Url = readEncryptionKeyFromHash();
    if (!(await verify(keyB64Url))) {
      keyB64Url = null;
      const candidates = [];
      const stored = encryptionKeyForSlug(slug);
      if (stored) {
        candidates.push(stored);
      }
      const pending = readSessionValue(ENC_PENDING_KEY);
      if (pending && !candidates.includes(pending)) {
        candidates.push(pending);
      }
      for (const candidate of candidates) {
        if (await verify(candidate)) {
          keyB64Url = candidate;
          break;
        }
      }
      if (!keyB64Url) {
        if (pending) {
          clearPendingEncryptionKey();
        }
        return;
      }
    }
    clearEncryptionSession(slug);
    rememberEncryptionKeyForSlug(slug, keyB64Url);
    const fragment = `#key=${keyB64Url}`;
    history.replaceState(null, "", window.location.pathname + window.location.search + fragment);
    for (const input of successEncrypted.querySelectorAll(".inline-copy input[readonly]")) {
      if (!input.value.includes("#key=")) {
        input.value += fragment;
      }
    }
    for (const button of successEncrypted.querySelectorAll("[data-copy]")) {
      const value = button.getAttribute("data-copy");
      if (value && !value.includes("#key=")) {
        button.setAttribute("data-copy", value + fragment);
      }
    }
    for (const link of successEncrypted.querySelectorAll("a[data-encrypted-link]")) {
      if (!link.href.includes("#key=")) {
        link.href += fragment;
      }
    }
    if (typeof window.addEventListener === "function") {
      window.addEventListener("pagehide", () => clearEncryptionSession());
    }
  })();
}
