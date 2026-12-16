/**
 * Editor de Blog Enriquecido + Visor en Vivo para /mi-panel/blog/
 * Soporta formato de texto, enlaces URL, subida/URL de fotos y embebido de videos (YouTube, Vimeo, MP4).
 */
document.addEventListener("DOMContentLoaded", () => {
  const workspace = document.querySelector("[data-blog-workspace]");
  if (!workspace) return;

  const form = workspace.closest("form");
  const titleInput = document.querySelector("#id_title");
  const excerptInput = document.querySelector("#id_excerpt");
  const statusSelect = document.querySelector("#id_status");
  const coverInput = document.querySelector("#id_cover_image");
  const coverClearCheckbox = document.querySelector("#cover_image-clear_id");
  const textarea = document.querySelector("#id_content");
  const canvas = document.querySelector("#blog-editor-canvas");

  // Elementos del Visor en Vivo
  const previewTitle = document.querySelector("#preview-title");
  const previewExcerpt = document.querySelector("#preview-excerpt");
  const previewStatus = document.querySelector("#preview-status");
  const previewCoverWrap = document.querySelector("#preview-cover-wrap");
  const previewCoverImg = document.querySelector("#preview-cover-img");
  const previewBody = document.querySelector("#preview-body");
  const wordCountBadge = document.querySelector("#editor-word-count");

  const uploadUrl = workspace.getAttribute("data-upload-url") || "";
  const csrfToken = form?.querySelector('input[name="csrfmiddlewaretoken"]')?.value || "";
  const initialCoverUrl = workspace.getAttribute("data-initial-cover") || "";

  let savedRange = null;
  let isHtmlSourceMode = false;
  let objectCoverUrl = null;

  // Forzar generación de párrafos <p> al presionar Enter
  try {
    document.execCommand("defaultParagraphSeparator", false, "p");
  } catch (_) {
    // Ignorar si el navegador no lo soporta
  }

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
  }

  function normalizeInitialContent(raw) {
    const trimmed = (raw || "").trim();
    if (!trimmed) return "<p><br></p>";
    if (/<\s*(p|h[1-6]|ul|ol|blockquote|figure|div|iframe|video|img)\b/i.test(trimmed)) {
      return trimmed;
    }
    return trimmed
      .split(/\n\s*\n/)
      .map((para) => {
        const lines = para
          .split("\n")
          .map((l) => escapeHtml(l.trim()))
          .filter(Boolean);
        return lines.length ? `<p>${lines.join("<br>")}</p>` : "";
      })
      .filter(Boolean)
      .join("\n");
  }

  function saveSelection() {
    const sel = window.getSelection();
    if (!sel || sel.rangeCount === 0) return;
    const range = sel.getRangeAt(0);
    if (canvas.contains(range.commonAncestorContainer)) {
      savedRange = range.cloneRange();
    }
  }

  function restoreSelection() {
    canvas.focus();
    if (!savedRange) return;
    const sel = window.getSelection();
    if (!sel) return;
    sel.removeAllRanges();
    sel.addRange(savedRange);
  }

  function insertHtmlAtCursor(html) {
    if (isHtmlSourceMode) {
      const start = textarea.selectionStart || 0;
      const end = textarea.selectionEnd || 0;
      textarea.value = textarea.value.slice(0, start) + html + textarea.value.slice(end);
      syncFromTextarea();
      return;
    }
    restoreSelection();
    const sel = window.getSelection();
    if (!sel || sel.rangeCount === 0) {
      canvas.insertAdjacentHTML("beforeend", html);
    } else {
      const range = sel.getRangeAt(0);
      range.deleteContents();
      const temp = document.createElement("div");
      temp.innerHTML = html;
      const frag = document.createDocumentFragment();
      let lastNode = null;
      while (temp.firstChild) {
        lastNode = frag.appendChild(temp.firstChild);
      }
      range.insertNode(frag);
      if (lastNode) {
        const after = range.cloneRange();
        after.setStartAfter(lastNode);
        after.collapse(true);
        sel.removeAllRanges();
        sel.addRange(after);
        savedRange = after.cloneRange();
      }
    }
    syncFromCanvas();
  }

  function updateLivePreview() {
    if (previewTitle && titleInput) {
      previewTitle.textContent = titleInput.value.trim() || "Título de tu artículo...";
    }
    if (previewExcerpt && excerptInput) {
      const ex = excerptInput.value.trim();
      previewExcerpt.textContent =
        ex || "Aquí aparecerá el resumen o extracto introductorio de tu publicación.";
    }
    if (previewStatus && statusSelect) {
      const isPub = statusSelect.value === "publicado";
      previewStatus.textContent = isPub
        ? "Publicado · Vista en vivo"
        : "Borrador · Vista en vivo";
    }

    const currentHtml = textarea.value.trim();
    if (previewBody) {
      previewBody.innerHTML =
        currentHtml && currentHtml !== "<p><br></p>"
          ? currentHtml
          : '<p style="color: var(--color-text-muted);">Comienza a escribir en el editor para previsualizar el contenido aquí en tiempo real...</p>';
    }

    if (wordCountBadge) {
      const plain = (canvas.innerText || "").trim();
      const words = plain ? plain.split(/\s+/).length : 0;
      const mins = Math.max(1, Math.round(words / 190));
      wordCountBadge.textContent = `${words} palabras · ~${mins} min de lectura`;
    }
  }

  function syncFromCanvas() {
    textarea.value = canvas.innerHTML.trim();
    updateLivePreview();
  }

  function syncFromTextarea() {
    canvas.innerHTML = textarea.value || "<p><br></p>";
    updateLivePreview();
  }

  // Inicializar contenido
  canvas.innerHTML = normalizeInitialContent(textarea.value);
  textarea.value = canvas.innerHTML;

  // Portada en vivo
  function refreshCoverPreview() {
    if (!previewCoverWrap || !previewCoverImg) return;
    if (coverClearCheckbox && coverClearCheckbox.checked) {
      previewCoverWrap.hidden = true;
      return;
    }
    const file = coverInput?.files?.[0];
    if (file) {
      if (objectCoverUrl) URL.revokeObjectURL(objectCoverUrl);
      objectCoverUrl = URL.createObjectURL(file);
      previewCoverImg.src = objectCoverUrl;
      previewCoverWrap.hidden = false;
      return;
    }
    if (initialCoverUrl) {
      previewCoverImg.src = initialCoverUrl;
      previewCoverWrap.hidden = false;
    } else {
      previewCoverWrap.hidden = true;
    }
  }

  refreshCoverPreview();
  updateLivePreview();

  // Eventos de sincronización en vivo
  ["keyup", "mouseup", "focus"].forEach((evt) => canvas.addEventListener(evt, saveSelection));
  canvas.addEventListener("input", syncFromCanvas);
  textarea.addEventListener("input", syncFromTextarea);
  titleInput?.addEventListener("input", updateLivePreview);
  excerptInput?.addEventListener("input", updateLivePreview);
  statusSelect?.addEventListener("change", updateLivePreview);
  coverInput?.addEventListener("change", refreshCoverPreview);
  coverClearCheckbox?.addEventListener("change", refreshCoverPreview);

  form?.addEventListener("submit", () => {
    if (!isHtmlSourceMode) {
      textarea.value = canvas.innerHTML.trim();
    }
  });

  // Modos de distribución (Dividido | Solo Editor | Solo Visor)
  workspace.querySelectorAll("[data-layout-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const mode = btn.getAttribute("data-layout-mode");
      workspace.setAttribute("data-mode", mode);
      workspace.querySelectorAll("[data-layout-mode]").forEach((b) => b.classList.remove("is-active"));
      btn.classList.add("is-active");
    });
  });

  // Comandos directos de la barra de herramientas
  workspace.querySelectorAll("[data-editor-cmd]").forEach((btn) => {
    btn.addEventListener("mousedown", (e) => {
      // Evita perder el foco del texto seleccionado al pulsar botones de formato
      e.preventDefault();
    });

    btn.addEventListener("click", () => {
      const cmd = btn.getAttribute("data-editor-cmd");
      const val = btn.getAttribute("data-editor-val") || null;

      if (cmd === "toggleSource") {
        isHtmlSourceMode = !isHtmlSourceMode;
        if (isHtmlSourceMode) {
          textarea.value = canvas.innerHTML.trim();
          canvas.hidden = true;
          textarea.hidden = false;
          btn.classList.add("is-active");
        } else {
          canvas.innerHTML = textarea.value || "<p><br></p>";
          textarea.hidden = true;
          canvas.hidden = false;
          btn.classList.remove("is-active");
        }
        updateLivePreview();
        return;
      }

      if (isHtmlSourceMode) return;
      restoreSelection();

      if (cmd === "formatBlock" && val) {
        document.execCommand("formatBlock", false, `<${val}>`);
      } else {
        document.execCommand(cmd, false, val);
      }
      saveSelection();
      syncFromCanvas();
    });
  });

  // =========================================================================
  // Modales: Enlace URL, Foto (Subida o URL) y Video (YouTube / Vimeo / MP4)
  // =========================================================================
  function openModal(modalId) {
    saveSelection();
    const modal = document.getElementById(modalId);
    if (!modal) return;
    modal.hidden = false;
    const firstInput = modal.querySelector("input:not([type='hidden']):not([type='checkbox'])");
    firstInput?.focus();
  }

  function closeAllModals() {
    document.querySelectorAll("[data-editor-modal]").forEach((m) => {
      m.hidden = true;
    });
  }

  document.querySelectorAll("[data-open-modal]").forEach((btn) => {
    btn.addEventListener("mousedown", () => saveSelection());
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-open-modal");
      if (targetId === "modal-link") {
        const textField = document.querySelector("#link-modal-text");
        const urlField = document.querySelector("#link-modal-url");
        const selectedText = savedRange ? savedRange.toString().trim() : "";
        if (textField) textField.value = selectedText;
        if (urlField) urlField.value = "https://";
      }
      openModal(targetId);
    });
  });

  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", closeAllModals);
  });

  document.querySelectorAll("[data-editor-modal]").forEach((backdrop) => {
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) closeAllModals();
    });
  });

  // 1. Insertar Enlace / URL
  document.querySelector("#btn-insert-link")?.addEventListener("click", () => {
    const rawUrl = (document.querySelector("#link-modal-url")?.value || "").trim();
    const rawText = (document.querySelector("#link-modal-text")?.value || "").trim();
    const newTab = document.querySelector("#link-modal-blank")?.checked;

    if (!rawUrl || rawUrl === "https://") return;
    const label = escapeHtml(rawText || rawUrl);
    const safeHref = escapeHtml(rawUrl);
    const targetAttrs = newTab ? ' target="_blank" rel="noopener noreferrer"' : "";
    insertHtmlAtCursor(`<a href="${safeHref}"${targetAttrs}>${label}</a>`);
    closeAllModals();
  });

  // 2. Insertar Foto (Subiendo archivo con Pillow o mediante URL externa)
  function buildImageFigureHtml(url, altText, captionText) {
    const safeUrl = escapeHtml(url);
    const safeAlt = escapeHtml(altText || captionText || "Imagen del artículo");
    const captionHtml = captionText
      ? `<figcaption>${escapeHtml(captionText)}</figcaption>`
      : "";
    return `<figure class="blog-figure"><img src="${safeUrl}" alt="${safeAlt}" loading="lazy">${captionHtml}</figure><p><br></p>`;
  }

  document.querySelector("#btn-insert-photo")?.addEventListener("click", async () => {
    const fileInput = document.querySelector("#photo-modal-file");
    const urlInput = document.querySelector("#photo-modal-url");
    const altInput = document.querySelector("#photo-modal-alt");
    const captionInput = document.querySelector("#photo-modal-caption");
    const statusBox = document.querySelector("#photo-modal-status");
    const insertBtn = document.querySelector("#btn-insert-photo");

    const alt = (altInput?.value || "").trim();
    const caption = (captionInput?.value || "").trim();
    const file = fileInput?.files?.[0];
    const externalUrl = (urlInput?.value || "").trim();

    if (statusBox) statusBox.textContent = "";

    if (file && uploadUrl) {
      const formData = new FormData();
      formData.append("image", file);
      insertBtn.disabled = true;
      if (statusBox) statusBox.textContent = "Subiendo imagen...";

      try {
        const resp = await fetch(uploadUrl, {
          method: "POST",
          headers: { "X-CSRFToken": csrfToken },
          body: formData,
        });
        const data = await resp.json();
        if (!resp.ok || !data.ok) {
          if (statusBox) statusBox.textContent = data.error || "No se pudo subir la imagen.";
          insertBtn.disabled = false;
          return;
        }
        insertHtmlAtCursor(buildImageFigureHtml(data.url, alt, caption));
        fileInput.value = "";
        if (urlInput) urlInput.value = "";
        if (altInput) altInput.value = "";
        if (captionInput) captionInput.value = "";
        insertBtn.disabled = false;
        closeAllModals();
      } catch (_) {
        if (statusBox) statusBox.textContent = "Error de red al subir la imagen.";
        insertBtn.disabled = false;
      }
      return;
    }

    if (externalUrl) {
      insertHtmlAtCursor(buildImageFigureHtml(externalUrl, alt, caption));
      if (urlInput) urlInput.value = "";
      if (altInput) altInput.value = "";
      if (captionInput) captionInput.value = "";
      closeAllModals();
      return;
    }

    if (statusBox) {
      statusBox.textContent = "Selecciona un archivo de imagen o pega una URL válida.";
    }
  });

  // 3. Insertar Video (YouTube, YouTube Shorts, Vimeo o enlace directo MP4/WebM)
  function parseVideoEmbedHtml(rawUrl, captionText) {
    const trimmed = rawUrl.trim();
    if (!trimmed) return null;

    let playerHtml = "";

    // YouTube: watch?v=ID, youtu.be/ID, youtube.com/shorts/ID, youtube.com/embed/ID
    const ytMatch = trimmed.match(
      /(?:youtube(?:-nocookie)?\.com\/(?:watch\?.*v=|embed\/|shorts\/)|youtu\.be\/)([A-Za-z0-9_-]{11})/
    );
    if (ytMatch) {
      const videoId = ytMatch[1];
      playerHtml = `<iframe src="https://www.youtube-nocookie.com/embed/${videoId}" title="Video YouTube" loading="lazy" allowfullscreen referrerpolicy="strict-origin-when-cross-origin"></iframe>`;
    }

    // Vimeo: vimeo.com/ID o player.vimeo.com/video/ID
    if (!playerHtml) {
      const vimeoMatch = trimmed.match(/vimeo\.com\/(?:video\/)?(\d+)/);
      if (vimeoMatch) {
        const vimeoId = vimeoMatch[1];
        playerHtml = `<iframe src="https://player.vimeo.com/video/${vimeoId}" title="Video Vimeo" loading="lazy" allowfullscreen referrerpolicy="strict-origin-when-cross-origin"></iframe>`;
      }
    }

    // Archivo de video directo (.mp4, .webm, .ogg o URL http/https)
    if (!playerHtml && /^(https?:\/\/|\/)/i.test(trimmed)) {
      const safeSrc = escapeHtml(trimmed);
      playerHtml = `<video src="${safeSrc}" controls preload="metadata"></video>`;
    }

    if (!playerHtml) return null;

    const captionHtml = captionText
      ? `<figcaption>${escapeHtml(captionText)}</figcaption>`
      : "";
    return `<figure class="blog-figure"><div class="blog-video-embed">${playerHtml}</div>${captionHtml}</figure><p><br></p>`;
  }

  document.querySelector("#btn-insert-video")?.addEventListener("click", () => {
    const urlInput = document.querySelector("#video-modal-url");
    const captionInput = document.querySelector("#video-modal-caption");
    const statusBox = document.querySelector("#video-modal-status");

    const rawUrl = (urlInput?.value || "").trim();
    const caption = (captionInput?.value || "").trim();
    const embedHtml = parseVideoEmbedHtml(rawUrl, caption);

    if (!embedHtml) {
      if (statusBox) {
        statusBox.textContent = "Ingresa un enlace válido de YouTube, Vimeo o un archivo .mp4/.webm.";
      }
      return;
    }

    if (statusBox) statusBox.textContent = "";
    insertHtmlAtCursor(embedHtml);
    if (urlInput) urlInput.value = "";
    if (captionInput) captionInput.value = "";
    closeAllModals();
  });
});
