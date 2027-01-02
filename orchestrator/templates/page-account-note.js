  const NOTE_SHOWN_MS = 30000;
  const noteShown = {id: "", text: "", timer: 0};

  /**
   * @param account - a stored account, each key in its note covered by the hub.
   * @returns its note, and while it holds a cover the button that shows the plain note after the passkey and covers it
   * again; a click on it does not open the cell's input.
   */
  function noteView(account) {
    const shown = noteShown.id === account.id;
    const view = h("span", {"data-note": account.id}, shown ? noteShown.text : cellText(account, "note", 0));
    if (!shown && !account.note.includes(MASK)) {
      return view;
    }
    const button = iconBtn(shown ? "bi-eye-slash" : "bi-eye", `${shown ? "Cover" : "Show"} the note of ${account.email}`, "btn small ghost acc-pin", () => (shown ? coverNote() : showNote(account)),
      shown ? "Cover the key again" : "Show the whole note for 30 seconds; signed with the passkey");
    button.addEventListener("click", (event) => event.stopPropagation());
    view.append(button);
    return view;
  }

  const noteCell = (account) => accountCell(account, "note", noteView(account));

  function repaintNote(id) {
    const account = accountsView.data.accounts.find((item) => item.id === id);
    document.querySelectorAll(`[data-note="${id}"]`).forEach((node) => {
      const next = account ? noteView(account) : h("span", {});
      const button = node.contains(document.activeElement) ? next.querySelector("button") : null;
      node.replaceWith(next);
      if (button) {
        button.focus({preventScroll: true});
      }
    });
  }

  function coverNote() {
    const {id, timer} = noteShown;
    window.clearTimeout(timer);
    Object.assign(noteShown, {id: "", text: "", timer: 0});
    if (id !== "") {
      repaintNote(id);
    }
  }

  async function showNote(account) {
    const {id} = account;
    const label = `Show the note of ${account.email}`;
    const signed = await signedProof("/api/accounts/note/sign", {id}, label, undefined, [SignItems.items.accountNote(id)]);
    if (!signed) {
      return;
    }
    const result = await sendJson("/api/accounts/note", {id, proof: signed.proof});
    if (!result.ok) {
      toast(`${label}: not shown`, fail(result), false);
      return;
    }
    if (document.hidden || !document.querySelector(`[data-note="${id}"]`)) {
      return;
    }
    coverNote();
    Object.assign(noteShown, {id, text: result.data.note, timer: window.setTimeout(coverNote, NOTE_SHOWN_MS)});
    repaintNote(id);
  }

  /**
   * @param field - the key a save just changed.
   * @param account - the account as the hub answered it: a cover in its note stands for what looks like a key.
   */
  function noteHint(field, account) {
    if (field === "note" && account.note.includes(MASK)) {
      toast(`Note of ${account.email}: saved, it looks like it holds a key`, ["A note is no safe place for a key. Keep it in your password store and take it out of the note; the hub covers it wherever it shows the note."], false);
    }
  }

  function accountNoteBoot() {
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        coverNote();
      }
    });
    window.addEventListener("pagehide", coverNote);
    window.addEventListener("hashchange", coverNote);
  }
