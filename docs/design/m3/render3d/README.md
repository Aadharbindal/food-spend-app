# Realistic 3D renders and the approved sample

Offline tools behind the look approved on 2026-12-25 (spec 5.2). Not part of the app or its build.

- `tracer.html`: a WebGL2 path tracer. `render({name, w, h, spp, scene, el, turn})` draws one frame
  (scene 0 the kadhai, scene 1 the tile) and posts it to `serve.py`, which saves it in `out/`.
  It loads `food.png` (convert `food.jpg`) and `height.png`.
- `serve.py`: the local server on port 8791.
- `spin.py`: joins 120 kadhai frames into a seamless loop video.
- `tiles.py`: joins the tile frames.
- `pack_frames.py`: turns the rendered frames into the files the app plays,
  `app/assets/visuals/*.frames` (the format is described at its top) and their stills. Its first
  lines give the commands; both together take about 15 minutes.
- `tile_motion.py`: how the tile moves between two frames, worked out from its shape for
  `pack_frames.py`.
- `logo.html` + `logo.py`: the Spendish logo (approved 2026-12-26) and the app's icon files from it.
  The commands are at the top of `logo.py`. `logo.html` also renders the film the app opens with
  (`film()`, approved 2026-12-26), whose first frame is the splash screen.
- `icons.html`: the menu's 3D icons, all upright (the owner's rule: never turned to the side):
  `render({name:'home2',cutout:true,w:512,spp:2200,k:1})` with k 0 gear, 1 home, 2 receipt, 3 bars,
  4 plus. `orb.html` is the emerald ball (`#plain`: the one of the "+", without the white shine).
  `icons.html#plates` renders the plates of the chart on Home, `icons.html#mail` the envelope of the
  sign-in code. `pack_icons.py` puts them into the app.
- `sample2.src.html` + `parts.html`: the ten screens; `build3.py` and `pack2.py` pack them, the
  media and the photos into `all-screens-sample.html` (gitignored: 12 MB).

The food texture comes from the chole photo Unsplash XCL-jHI4BTU (Nosh Caterers), recorded in
`app/assets/dishes/manifest.json`. Frames used by the app were rendered with:
kadhai `w:900,h:750,spp:72,el:.5,turn:i/120*2*PI`; tile `w:560,h:560,spp:200,scene:1,el:.12,turn:i/288*2*PI`.
