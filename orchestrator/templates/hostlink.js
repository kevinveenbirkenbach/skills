  /**
   * @param {string} typed the code linking.py printed.
   * @param {number} slot the pairing slot the host row shows (host_view() after); the passkey signs only an offer
   * anchored to it, never one the hub moved ahead.
   * @returns {Promise<boolean>} whether the passkey paired the offered key; the passkey prompt names the code and the
   * key fingerprint this page computes from the offered keys, which the operator compares with the one the host
   * printed, and this browser then pins that key, replacing any older pin.
   */
  async function pairHost(typed, slot) {
    let shown = null;
    const label = async (data) => {
      const item = data && data.item;
      shown = item && typeof item.sign === "string" && typeof item.seal === "string" ? {seal: item.seal, fingerprint: await Connections.hostFingerprint(item.sign, item.seal)} : null;
      return shown ? `Pair the host with code ${typed}, key fingerprint ${shown.fingerprint}` : `Pair the host with code ${typed}`;
    };
    const offered = (data) => {
      const item = data && data.item;
      const shaped = item && shown && Object.keys(item).sort().join() === "after,fingerprint,kind,seal,sign" && item.kind === "host-pair" && item.seal === shown.seal && item.fingerprint === shown.fingerprint && item.after === slot;
      return shaped ? [{kind: "host-pair", sign: item.sign, seal: item.seal, fingerprint: shown.fingerprint, after: item.after}] : null;
    };
    const signed = await signedProof("/api/host/pair/sign", {code: typed}, label, undefined, answerBound(offered));
    if (!signed || !shown) {
      return false;
    }
    const result = await sendJson("/api/host/pair", {code: typed, proof: signed.proof});
    if (!result.ok || !result.data) {
      toast("This computer is not linked", fail(result), false);
      return false;
    }
    Connections.pinHost(globalThis.localStorage, shown);
    return true;
  }

  /**
   * @param {number} slot the pairing slot the host view names (host_view() after).
   * @returns {HTMLFormElement} the field for the code the terminal shows, which the passkey pairs; no offer is listed.
   */
  function pairForm(slot) {
    const code = h("input", {class: "field", type: "text", name: "code", required: true, autocomplete: "off", spellcheck: "false", placeholder: "ABCD-EFGH-IJKL",
      "aria-label": "Type the code your terminal shows", "data-no-history": "a pairing code is typed once"});
    const button = h("button", {type: "submit", class: "btn small primary"}, "Pair 🔑");
    const form = h("form", {class: "account-pair", novalidate: true}, h("label", {class: "acct-label"}, "Type the code your terminal shows", code), button, h("span", {class: "muted pair-slot"}, `Pairing slot #${slot}`));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const typed = code.value.trim();
      if (!typed) {
        toast("This computer is not linked", ["Type the code your terminal shows."], false);
        return;
      }
      button.disabled = true;
      const paired = await pairHost(typed, slot);
      button.disabled = false;
      if (paired) {
        code.value = "";
        await refreshAccount();
      }
    });
    return form;
  }

  /**
   * @returns {Element|null} step 1 of the set up: the button that puts the guided terminal step (connect.py accounts)
   * into the operator queue and the field for its code, with a warning when the hub's key is not the one this browser
   * pinned; once linked, the fingerprint with both folded away. Null while unread.
   */
  function hostRow() {
    const host = accountDom.view && accountDom.view.host;
    if (!host) {
      return null;
    }
    const pinned = Connections.sealingKey(accountDom.view, globalThis.localStorage);
    const steps = [
      h("p", {class: "muted"}, "Your keys stay on this computer, so the hub needs its okay once. The button adds one card for your terminal. Run it there: it shows a code to type here and then opens every service for you."),
      h("button", {type: "button", class: "btn small primary account-link", "data-tip": "Adds the card connect-accounts to Waits on Operator; it runs in your own terminal", on: {click: () => connectRow("accounts")}}, "Link this computer"),
      pairForm(host.after),
    ];
    const linked = host.paired && !pinned.error;
    return h("div", {class: "account-host", "data-paired": String(Boolean(host.paired))},
      linked ? h("p", {}, "This computer is linked · fingerprint ", h("code", {}, host.fingerprint)) : h("h3", {}, "1. Link this computer"),
      host.paired && pinned.error ? h("p", {class: "account-pin-warning", role: "alert"}, pinned.error) : null,
      ...(linked ? [h("details", {}, h("summary", {}, "Link again"), ...steps)] : steps));
  }

  function focusCode() {
    const code = accountDom.body.querySelector(".account-pair input");
    if (!code) {
      return;
    }
    const linkAgain = code.closest("details");
    if (linkAgain) {
      linkAgain.open = true;
    }
    code.focus();
  }

  /**
   * @param {string} place a service of Connections.FIRST, whose set up opens once the connections are read; any other
   * word opens the list with the cursor in the code field, as linking.py links it.
   * @returns {boolean} true: homeOpen() need not try again.
   */
  function openAccountAt(place) {
    openAccount(() => document.getElementById("operator-avatar")).then(() => {
      if (accountDom && Object.hasOwn(Connections.FIRST, place)) {
        serviceSheet(place);
      } else if (accountDom) {
        focusCode();
      }
    });
    return true;
  }
