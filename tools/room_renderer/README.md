# Room renderer spike assets

This local page embeds the official [Screeps renderer](https://github.com/screeps/renderer)
demo assets at commit `b836b44e2f909393daea1a61a2e38a16660a9ce2`.
`renderer.js`, `renderer-metadata.js`, `images/`, `resource-map.js`,
`sample.json`, and `terrain.json` come from that demo. The local `index.html`
is the original renderer spike page. `classic.html` uses the same `GameRenderer`
setup inside the new room client shell. It accepts live room state from Python
and keeps the renderer mounted while the surrounding tabs and sections change.

The distributed license and bundled dependency notices are alongside these files.
The sample is only shown until the first live room state and terrain arrive.
