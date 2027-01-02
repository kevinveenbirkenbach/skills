const NoPlace = (() => {
  "use strict";

  /**
   * @param {Object} scope the window of the page.
   * @returns {void} takes the browser's location service away from every script of the page (445); the header
   * Permissions-Policy forbids it too, but not every browser follows that one.
   */
  function forget(scope) {
    if (scope.Navigator) {
      delete scope.Navigator.prototype.geolocation;
    }
  }

  return {forget};
})();
NoPlace.forget(window);
