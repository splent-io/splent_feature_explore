const path = require('path');

module.exports = {
  entry: path.resolve(__dirname, './scripts.js'),
  output: {
    filename: 'explore.bundle.js',
    path: path.resolve(__dirname, '../dist'),
  },
  resolve: {
    fallback: {},
    // webpack runs from the product root and a feature cannot add to the
    // product's node_modules, so Mustache (the version uvlhub's lockfile
    // pinned) ships in assets/vendor.
    alias: {
      mustache$: path.resolve(__dirname, '../vendor/mustache-4.2.0.mjs'),
    },
  },
  mode: 'development',
};
