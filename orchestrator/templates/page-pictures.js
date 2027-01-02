  const PICTURES_KEPT = 60;
  const PICTURE_MS = 10000;
  const PICTURE_FAILED = "Picture not loaded, open it to try again";
  const pictureStore = new Map();
  const pictureSeen = new Map();

  /**
   * @param {Object} one a picture entry of a card: n, option, text, type, width, height, bytes, sha256 and src.
   * @returns {Promise<string>} the blob URL of the bytes the hub served, "" unless they are the ones the card names.
   */
  async function pictureRead(one) {
    try {
      const response = await fetch(one.src, {headers: {"X-Kvb-Orchestrator": "1"}, cache: "no-store", signal: AbortSignal.timeout(PICTURE_MS)});
      const data = response.ok ? await response.arrayBuffer() : new ArrayBuffer(0);
      const sha256 = hexOf(await globalThis.crypto.subtle.digest("SHA-256", data));
      return sha256 === one.sha256 ? URL.createObjectURL(new Blob([data], {type: one.type})) : "";
    } catch {
      return "";
    }
  }

  /**
   * @param {Object} one as pictureRead() takes it.
   * @returns {Promise<string>} pictureRead(), kept for the PICTURES_KEPT pictures asked for last, so a redraw of the
   * deck shows it at once; a failed one is asked for again the next time.
   */
  function pictureLoaded(one) {
    const kept = pictureStore.has(one.src) ? pictureStore.get(one.src) : {url: null, loading: null};
    pictureStore.delete(one.src);
    pictureStore.set(one.src, kept);
    kept.loading = kept.loading || pictureRead(one).then((url) => {
      kept.url = url;
      if (!url) {
        pictureStore.delete(one.src);
      }
      document.querySelectorAll(`[data-picture-src="${CSS.escape(one.src)}"]`).forEach((frame) => pictureFilled(frame, url));
      return url;
    });
    for (const [src, old] of [...pictureStore].slice(0, Math.max(0, pictureStore.size - PICTURES_KEPT))) {
      URL.revokeObjectURL(old.url || "");
      pictureStore.delete(src);
    }
    return kept.loading;
  }

  /**
   * @param {HTMLElement} frame a frame of pictureFrame().
   * @param {string|null} url the blob URL it shows, "" for a picture that failed, null while it loads. The picture
   * counts as seen once it is drawn in a frame that stands in the page.
   */
  function pictureFilled(frame, url) {
    const state = url === null ? "loading" : url ? "shown" : "failed";
    if (frame.dataset.state === state) {
      return;
    }
    frame.dataset.state = state;
    const {text, width, height, pictureSrc, sha256} = frame.dataset;
    const seen = () => frame.isConnected && pictureSeen.set(pictureSrc, sha256);
    frame.replaceChildren(url ? h("img", {src: url, alt: text, width, height, draggable: "false", on: {load: seen}})
      : h("span", {class: "picture-wait"}, icon(url === null ? "bi-hourglass-split" : "bi-image"), url === null ? "Loading" : `${PICTURE_FAILED}: `, url === null ? null : revealed(text)));
  }

  /**
   * @param {Object} one as pictureRead() takes it.
   * @returns {HTMLElement} the frame that shows the picture as soon as it is loaded, its text as the alternative text.
   */
  function pictureFrame(one) {
    const frame = h("span", {class: "picture-frame", "data-picture-src": one.src, "data-sha256": one.sha256, "data-text": one.text, "data-width": one.width, "data-height": one.height});
    const loading = pictureLoaded(one);
    pictureFilled(frame, pictureStore.get(one.src).url);
    loading.then((url) => pictureFilled(frame, url));
    return frame;
  }

  /**
   * @param {Object} item a decision with pictures (483).
   * @param {string|null} option the label whose pictures to show, "" for those of the card, null for all, each then
   * under the name of its option.
   * @returns {HTMLElement|null} the pictures small, each a button that shows it large; null for none.
   */
  function pictureStrip(item, option) {
    const shown = (item.pictures || []).filter((one) => option === null || one.option === option);
    const thumb = (one) => {
      const named = option === null && one.option ? one.option : "";
      return h("button", {
        type: "button", class: "picture-thumb", "data-picture": one.src, "aria-haspopup": "dialog", title: revealed(one.text), "aria-label": revealed(`Show large: ${named ? `${named}: ` : ""}${one.text}`),
        on: {click: (event) => {
          event.stopPropagation();
          pictureView(item, one.n);
        }},
      }, pictureFrame(one), named ? h("span", {class: "picture-of"}, revealed(named)) : null);
    };
    return shown.length ? h("div", {class: "pictures", role: "group", "aria-label": option ? `Pictures of ${revealed(option)}` : "Pictures"}, shown.map(thumb)) : null;
  }

  /**
   * @param {Object} item a decision with pictures.
   * @param {Object} option one of its options.
   * @param {HTMLElement} row the option as the dialog draws it.
   * @returns {HTMLElement} the row with the pictures of the option beside it.
   */
  function pictured(item, option, row) {
    const strip = pictureStrip(item, option.label);
    return strip ? h("div", {class: "option-pictured"}, row, strip) : row;
  }

  /**
   * @param {Object} item a decision with pictures.
   * @param {boolean} lapsed whether its options are no longer shown.
   * @returns {HTMLElement|null} every picture when no option row holds them: a Yes/No choice, which its buttons
   * answer, or a lapsed dialog; null otherwise.
   */
  const loosePictures = (item, lapsed) => (lapsed || Answers.pair(item) ? pictureStrip(item, null) : null);

  /**
   * @param {Object[]} pictures the pictures of a card.
   * @param {number} at the place of the one shown.
   * @returns {number} the place of the picture to stand beside it: the next one of another option, else the next one.
   */
  function pictureBeside(pictures, at) {
    const after = pictures.map((_, step) => (at + step + 1) % pictures.length).filter((place) => place !== at);
    return [...after.filter((place) => pictures[place].option !== pictures[at].option), ...after][0];
  }

  /**
   * @param {Object} item a decision with pictures.
   * @param {number} number the n of the picture to show first.
   * Shows it large in a sheet: the arrow keys, the buttons and S for two side by side work there, Esc closes it and
   * gives the focus back to the small picture, so the choice made so far stays as it is.
   */
  function pictureView(item, number) {
    const {pictures} = item;
    const view = {at: Math.max(0, pictures.findIndex((one) => one.n === number)), paired: false};
    const stage = h("div", {class: "picture-stage"});
    const count = h("span", {class: "picture-count", "aria-live": "polite"});
    const figure = (one) => h("figure", {class: "picture-large", "data-picture-large": one.n}, pictureFrame(one),
      h("figcaption", {}, one.option ? h("strong", {}, revealed(one.option)) : null, h("span", {}, revealed(one.text))));
    const step = (move) => {
      view.at = (view.at + move + pictures.length) % pictures.length;
      draw();
    };
    const pair = iconBtn("bi-layout-split", "Side by side", "btn small ghost picture-pair", () => {
      view.paired = !view.paired;
      draw();
    }, "Two pictures side by side (S)");
    const draw = () => {
      const shown = [view.at, ...(view.paired ? [pictureBeside(pictures, view.at)] : [])];
      stage.dataset.paired = String(view.paired);
      stage.replaceChildren(...shown.map((place) => figure(pictures[place])));
      count.textContent = `${shown.map((place) => place + 1).join(" and ")} of ${pictures.length}`;
      pair.setAttribute("aria-pressed", String(view.paired));
    };
    const moves = {ArrowLeft: () => step(-1), ArrowUp: () => step(-1), ArrowRight: () => step(1), ArrowDown: () => step(1), s: () => pair.click(), z: closeSheet};
    const root = h("section", {class: "picture-view", tabindex: "-1", "aria-label": "Picture, arrow keys for the next one", on: {keydown: (event) => {
      const move = event.altKey || event.ctrlKey || event.metaKey || (pictures.length < 2 && event.key.toLowerCase() !== "z") ? null : moves[event.key.length === 1 ? event.key.toLowerCase() : event.key];
      if (move) {
        event.preventDefault();
        event.stopPropagation();
        move();
      }
    }}}, stage, pictures.length > 1 ? h("div", {class: "picture-bar"}, iconBtn("bi-chevron-left", "Previous picture", "btn small ghost picture-before", () => step(-1)), count,
      iconBtn("bi-chevron-right", "Next picture", "btn small ghost picture-after", () => step(1)), pair) : null);
    draw();
    openSheet("Picture", root, true);
    onSheetLeave(() => {
      const opener = [...document.querySelectorAll("#main .picture-thumb")].find((node) => node.dataset.picture === pictures.find((one) => one.n === number).src);
      if (opener) {
        opener.focus({preventScroll: true});
      }
    });
    root.focus({preventScroll: true});
  }

  /**
   * @param {HTMLElement} article the front card.
   * @returns {boolean} whether it has a picture, whose first one now shows large, or without one a changed picture in
   * an open file, whose view buttons now hold the focus.
   */
  function frontPicture(article) {
    const thumb = article.querySelector(".picture-thumb");
    if (thumb) {
      thumb.click();
    }
    return Boolean(thumb) || imageFocus(article);
  }

  /**
   * @param {Object} card a decision card or inbox item.
   * @returns {Object} signing.pictures_shown() of its pictures as the page showed them, which a pick signs with the
   * documents; the sha256 of one this page never showed is "". Nothing is loaded for it.
   */
  function picturesShown(card) {
    return Object.fromEntries(card.pictures.map((one) => [`picture:${one.n}`, {option: one.option, text: one.text, sha256: pictureSeen.has(one.src) ? pictureSeen.get(one.src) : ""}]));
  }

  /**
   * @param {Object} card as picturesShown() takes it.
   * @returns {string} why it cannot be signed now, naming the first picture this page never showed; "" otherwise.
   */
  function pictureMissing(card) {
    const missing = Object.values(picturesShown(card)).find((one) => !one.sha256);
    return missing ? `This page has not shown a picture of the card: ${revealed(missing.text)}` : "";
  }
