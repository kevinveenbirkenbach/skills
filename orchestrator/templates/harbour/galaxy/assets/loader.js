const HarbourGalaxyLoader = (() => {
  "use strict";
  const ROUTE = "/harbour/models";
  const MODULES = ["/vendor/three-gltf-loader.js", "/vendor/three-skeleton-utils.js"];
  const BITMAP = {premultiplyAlpha: "none", colorSpaceConversion: "none"};

  /**
   * @param {Object} model a manifest entry {name, digest}.
   * @returns {string} the model's URL on the hub, carrying its digest (407 decision 11).
   */
  const url = (model) => `${ROUTE}/${model.digest}/${model.name}.glb`;

  /**
   * @param {Object} parser the GLTFParser of one model.
   * @returns {Object} a GLTFLoader plugin that decodes the model's pictures through an image element into bitmaps:
   * GLTFLoader's own ImageBitmapLoader fetch()es the blob: URL of every picture a GLB embeds, which the page's
   * connect-src 'self' refuses, so every model would draw untextured; img-src blob: admits the image element.
   */
  function pictures(parser) {
    const loader = {
      isImageBitmapLoader: true,
      load(link, onLoad, onProgress, onError) {
        const image = new Image();
        image.src = link;
        image.decode().then(() => createImageBitmap(image, BITMAP)).then(onLoad, onError);
      },
    };
    const loadTexture = (index) => {
      const source = parser.json.textures[index].source;
      return source === undefined ? null : parser.loadTextureImage(index, source, loader);
    };
    return {name: "harbour_pictures", loadTexture};
  }

  /**
   * @param {Object} scene a parsed model no load of which is in a scene any more.
   */
  function dispose(scene) {
    scene.traverse((node) => {
      if (node.geometry) {
        node.geometry.dispose();
      }
      [node.material || []].flat().forEach((material) => {
        Object.values(material).filter((value) => value && value.isTexture).forEach((texture) => {
          texture.dispose();
          if (texture.image && typeof texture.image.close === "function") {
            texture.image.close();
          }
        });
        material.dispose();
      });
    });
  }

  /**
   * @param {Object} manifest {budgets, models}: the triangle budget of each model class (408 decision 4) and per model
   * {name, class, digest, triangles}, as harbour/galaxy/assets/models.json lists them.
   * @param {Function} modules () => Promise of [the GLTFLoader module, the SkeletonUtils module] of the page's three.js.
   * @param {Function} fetcher (url) => Promise of a fetch() answer.
   * @returns {Object} {names, load, release} over that manifest; each model is fetched and parsed once until released.
   */
  function create(manifest, modules, fetcher) {
    const models = new Map(manifest.models.map((model) => [model.name, model]));
    const cache = new Map();

    async function read(model) {
      const [{GLTFLoader}, SkeletonUtils] = await modules();
      const answer = await fetcher(url(model));
      if (!answer.ok) {
        throw new Error(`model ${model.name}: ${answer.status}`);
      }
      const loader = new GLTFLoader();
      loader.register(pictures);
      const parsed = await loader.parseAsync(await answer.arrayBuffer(), "");
      parsed.scene.name = model.name;
      parsed.scene.animations = parsed.animations;
      return {scene: parsed.scene, clone: SkeletonUtils.clone};
    }

    /**
     * @returns {string[]} the name of every model of the manifest, in its order.
     */
    const names = () => manifest.models.map((model) => model.name);

    /**
     * @param {Object} THREE the three.js module the page draws with, /vendor/three.module.js.
     * @param {string} name a model name of the manifest.
     * @returns {Promise} a THREE.Object3D of its own for each call, named after the model, its clips as animations,
     * sharing geometry, materials and pictures with every other load of the model. Rejected for a name the manifest
     * lacks or a model above its class budget, both before any request, for a model the hub does not serve, and when
     * the loader parsed with another three.js than THREE.
     */
    function load(THREE, name) {
      const model = models.get(name);
      if (!model) {
        return Promise.reject(new Error(`no model ${name}`));
      }
      const budget = manifest.budgets[model.class];
      if (!(model.triangles <= budget)) {
        return Promise.reject(new Error(`model ${name}: ${model.triangles} triangles pass the ${model.class} budget ${budget}`));
      }
      if (!cache.has(name)) {
        const reading = read(model);
        cache.set(name, reading);
        reading.catch(() => {
          if (cache.get(name) === reading) {
            cache.delete(name);
          }
        });
      }
      return cache.get(name).then(({scene, clone}) => {
        if (!(scene instanceof THREE.Object3D)) {
          throw new Error(`model ${name}: parsed with another three.js than the page's`);
        }
        return clone(scene);
      });
    }

    /**
     * @param {string} name a model none of whose loads is in a scene any more (408 decision 11).
     * @returns {Promise} settles once its geometry, materials and pictures are freed; the next load fetches it anew.
     */
    async function release(name) {
      const reading = cache.get(name);
      if (!reading) {
        return;
      }
      cache.delete(name);
      const parsed = await reading.catch(() => null);
      if (parsed) {
        dispose(parsed.scene);
      }
    }

    return {names, load, release};
  }

  let page = null;
  const bound = () => page || (page = create(HARBOUR_MODELS, () => Promise.all(MODULES.map((link) => import(link))), (link) => fetch(link)));

  return {MODULES, create, names: () => bound().names(), load: (THREE, name) => bound().load(THREE, name), release: (name) => bound().release(name)};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxyLoader;
}
