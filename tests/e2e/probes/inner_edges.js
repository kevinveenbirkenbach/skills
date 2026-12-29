(node) => {
  const [edge, style] = [node.getBoundingClientRect(), getComputedStyle(node)];
  return {left: edge.left + parseFloat(style.borderLeftWidth) + parseFloat(style.paddingLeft), right: edge.left + node.clientLeft + node.clientWidth - parseFloat(style.paddingRight)};
};
