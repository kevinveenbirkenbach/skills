/**
 * @returns {object} the slide that is open after a finger went over the page: to the left, to the right, steeply down, and to
 * the left over a table or a piece of code
 */
() => {
  const swipe = (across, down, target) => {
    const at = (clientX, clientY) => [new Touch({identifier: 1, target, clientX, clientY})];
    target.dispatchEvent(new TouchEvent("touchstart", {bubbles: true, touches: at(200, 200)}));
    target.dispatchEvent(new TouchEvent("touchend", {bubbles: true, changedTouches: at(200 + across, 200 + down)}));
    return document.querySelector(".slide.on").id;
  };
  const open = () => document.querySelector(".slide.on");
  return {left: swipe(-120, 10, open()), right: swipe(120, 10, open()), steep: swipe(-120, 90, open()), inside: swipe(-120, 10, open().querySelector(".scroll, pre"))};
}
