(name) => {
  const unmasked = 0x9246;
  const read = WebGL2RenderingContext.prototype.getParameter;
  WebGL2RenderingContext.prototype.getParameter = function (key) {
    return key === unmasked ? name : read.call(this, key);
  };
}
