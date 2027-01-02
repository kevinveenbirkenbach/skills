  const imageView = {lists: new Map(), views: new Map()};
  const IMAGE_BUTTONS = {
    pair: ["bi-layout-split", "Side by side", "Side by side: the picture before and after the change"],
    swipe: ["bi-arrow-left-right", "Swipe", "Swipe: both on one place, the slider moves the border between before and after"],
    overlay: ["bi-layers", "Overlay", "Overlay: both on one place, the slider fades from before to after"],
  };
  const IMAGE_KEYS = ["Tab", "Enter", " "];
  const IMAGE_SLIDER = {swipe: "Border between before and after", overlay: "Share of the picture after the change"};
  const IMAGE_UNHELD = "Not shown: this card holds no picture of the file.";
  const IMAGE_UNREAD = "Not shown: the hub did not hand over the list of pictures, so this card may hold one. Reload the page to ask again.";
  const IMAGE_UNCOVERED = "For comparison only: your signature covers the picture after the change, not this one.";

  /**
   * @param {Object} source filesSource() of the card.
   * @returns {Promise<Object|null>} the sides the hub lists per path, {} for a card without pictures, null when the hub
   * gave no list; one request per card and digest, asked again after a failure.
   */
  function imageList(source) {
    const key = `${ImageDiff.route(source, "")}#${source.digest}`;
    if (!imageView.lists.has(key)) {
      imageView.lists.set(key, fetch(ImageDiff.route(source, ""), {cache: "no-store"})
        .then((response) => (response.ok ? response.json() : response.status === 404 ? {images: {}} : Promise.reject(new Error(String(response.status)))))
        .then((found) => found.images || {})
        .catch(() => {
          imageView.lists.delete(key);
          return null;
        }));
    }
    return imageView.lists.get(key);
  }

  /**
   * @param {string[][]} rows [name, value] of each fact.
   * @returns {HTMLElement} the facts of a file that shows no picture.
   */
  const imageFacts = (rows) => h("dl", {class: "image-facts"}, rows.map(([name, value]) => h("div", {}, h("dt", {}, name), h("dd", {}, h("code", {}, value)))));

  /**
   * @param {Object} file an opaque diff entry.
   * @returns {HTMLElement} its name, size and checksum.
   */
  function imageUnshown(file) {
    const signed = ImageDiff.signedSide(file);
    return imageFacts([["Name", revealed(file.path)], ...(signed ? [["Size", `${signed.bytes} bytes`], ["SHA-256", signed.sha256]] : [])]);
  }

  /**
   * @param {Object} one a side of ImageDiff.drawn().
   * @param {HTMLElement} size the element that says how large the picture is.
   * @returns {HTMLElement} the picture in a frame; one that moves stands still until it is pointed at or focused; one
   * the browser cannot draw says so.
   */
  function imageFrame(one, size) {
    const frame = pictureFrame(one.picture);
    const root = one.picture.moving ? h("div", {class: "image-still", tabindex: "0", role: "group", "aria-label": revealed(`${one.picture.text}, plays while it has the focus`)}, frame) : h("div", {class: "image-plain"}, frame);
    pictureLoaded(one.picture).then(() => {
      const image = frame.querySelector("img");
      return image ? image.decode().then(() => image) : null;
    }).then((image) => {
      if (!image) {
        return;
      }
      size.textContent = `${image.naturalWidth} × ${image.naturalHeight} px, ${bytesText(one.bytes)}`;
      if (one.picture.moving) {
        const [width, height] = ImageDiff.stillSize(image.naturalWidth, image.naturalHeight);
        const still = h("canvas", {width, height, "aria-hidden": "true"});
        still.getContext("2d").drawImage(image, 0, 0, width, height);
        root.prepend(still);
      }
    }).catch(() => root.replaceChildren(h("p", {class: "muted"}, "This browser cannot draw the picture.")));
    return root;
  }

  /**
   * @param {Object} one a side of ImageDiff.drawn().
   * @returns {HTMLElement} the side under its label with its size, or why it is not shown.
   */
  function imageSide(one) {
    const size = h("span", {class: "muted"}, bytesText(one.bytes));
    return h("figure", {class: "image-side", "data-side": one.side},
      h("figcaption", {}, h("strong", {}, one.label), size, one.covered ? null : h("span", {class: "muted image-uncovered", "data-tip": IMAGE_UNCOVERED}, "for comparison, not signed")),
      one.picture ? imageFrame(one, size) : [h("p", {class: "muted image-reason"}, `Not shown: ${one.reason}`), imageFacts([["Size", `${one.bytes} bytes`], one.sha256 ? ["SHA-256", one.sha256] : ["Git object", one.oid]])]);
  }

  /**
   * @param {HTMLElement} article the front card.
   * @returns {boolean} whether an open file of it compares two pictures; the pressed view button of the first one then
   * holds the focus.
   */
  function imageFocus(article) {
    const button = article.querySelector('details[open] .image-view[aria-pressed="true"]');
    if (button) {
      button.focus();
    }
    return Boolean(button);
  }

  /**
   * @param {KeyboardEvent} event a key on the view buttons or the slider: the ones that press and leave a control stay
   * with it, as the deck would close the file, open the file mode or run its main action on them.
   */
  function imageKeys(event) {
    if (IMAGE_KEYS.includes(event.key)) {
      event.stopPropagation();
    }
  }

  /**
   * @param {string} key the file its view is kept under.
   * @param {Object[]} shown ImageDiff.drawn() of the file, both sides pictures.
   * @returns {HTMLElement} the sides with the buttons of the three views, and the slider of the two that lay one side
   * over the other.
   */
  function imageCompare(key, shown) {
    const root = h("div", {class: "image-compare"});
    const sides = shown.map(imageSide);
    const stage = h("div", {class: "image-stage"}, sides);
    const {at, view} = ImageDiff.changed(imageView.views, key, {});
    const slider = h("input", {type: "range", class: "image-slider", min: "0", max: "100", step: "1", value: String(at), on: {input: () => {
      ImageDiff.changed(imageView.views, key, {at: Number(slider.value)});
      moved();
    }}});
    const moved = () => {
      tinted(stage, "--at", `${slider.value}%`);
      slider.setAttribute("aria-valuetext", `${slider.value} percent`);
    };
    const buttons = ImageDiff.VIEWS.map((name) => {
      const [glyph, label, hint] = IMAGE_BUTTONS[name];
      return iconBtn(glyph, label, "btn small image-view", (event) => {
        event.preventDefault();
        event.stopPropagation();
        ImageDiff.changed(imageView.views, key, {view: name});
        picked(name);
      }, hint);
    });
    const picked = (name) => {
      root.dataset.view = name;
      buttons.forEach((button, index) => {
        const on = ImageDiff.VIEWS[index] === name;
        button.setAttribute("aria-pressed", String(on));
        button.classList.toggle("soft", on);
        button.classList.toggle("ghost", !on);
      });
      slider.hidden = name === "pair";
      slider.setAttribute("aria-label", IMAGE_SLIDER[name] || IMAGE_SLIDER.swipe);
    };
    picked(view);
    moved();
    root.append(h("div", {class: "image-views", role: "group", "aria-label": "View of the two pictures", on: {keydown: imageKeys}}, buttons, slider), stage);
    return root;
  }

  /**
   * @param {HTMLElement} root the block of a file that shows no picture.
   * @param {string} words why, below its facts, "" for a file nobody expects one of.
   */
  function imageMissing(root, words) {
    root.dataset.state = "none";
    if (words) {
      root.append(h("p", {class: "muted image-reason"}, words));
    }
  }

  /**
   * @param {Object} card a Match card or an inbox item, as FileMode.sourceOf() takes it.
   * @param {Object} file its diff entry.
   * @param {string} closed the reason the hub ships the file closed (241), "" for a file named like a picture (336).
   * @returns {HTMLElement|null} the pictures of the file before and after the change, asked for once the block shows on
   * the screen; name, size and checksum of an opaque file without, and why one named like a picture shows none; null for
   * a file that is neither.
   */
  function imageBlock(card, file, closed) {
    const source = filesSource(card);
    if (!ImageDiff.asks(file)) {
      return null;
    }
    const root = h("div", {class: "image-diff", "data-state": "waiting"}, file.status === "B" ? imageUnshown(file) : null);
    const unheld = file.status === "B" && !closed ? IMAGE_UNHELD : "";
    if (!source || source.kind === "decision") {
      imageMissing(root, unheld);
      return root;
    }
    const seen = new IntersectionObserver((entries) => {
      if (!entries.some((entry) => entry.isIntersecting)) {
        return;
      }
      seen.disconnect();
      imageList(source).then((images) => {
        if (images === null) {
          imageMissing(root, closed ? "" : IMAGE_UNREAD);
          return;
        }
        const sides = Object.hasOwn(images, file.path) ? ImageDiff.drawn(source, file, images[file.path]) : [];
        if (!sides.length) {
          imageMissing(root, unheld);
          return;
        }
        root.dataset.state = "shown";
        root.replaceChildren(ImageDiff.comparable(sides) ? imageCompare(fileModeKey(source, file.path), sides) : h("div", {class: "image-stage"}, sides.map(imageSide)));
      });
    });
    seen.observe(root);
    return root;
  }
