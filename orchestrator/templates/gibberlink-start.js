window.fetch = () => Promise.reject(new TypeError("the Gibberlink encoder has no network"));
Gibberlink.serve(window, ggwave_factory({print: () => undefined, printErr: () => undefined}));
