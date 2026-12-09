# Room renderer spike assets

This local page embeds the official [Screeps renderer](https://github.com/screeps/renderer)
demo assets at commit `b836b44e2f909393daea1a61a2e38a16660a9ce2`.
`renderer.js`, `renderer-metadata.js`, `images/`, `resource-map.js`,
`sample.json`, and `terrain.json` come from that demo. The local `index.html`
uses the same `GameRenderer` setup, then accepts one live room state from Python.

The distributed license and bundled dependency notices are alongside these files.
The sample is only shown until the first live room state and terrain arrive.
