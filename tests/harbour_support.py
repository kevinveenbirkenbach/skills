from __future__ import annotations

LAYOUT = r"""
const harbourLayout = (layoutPath) => {
  const beside = (name) => require(require("path").join(require("path").dirname(layoutPath), name));
  global.HarbourQuay = beside("quay.js");
  return require(layoutPath);
};
"""
