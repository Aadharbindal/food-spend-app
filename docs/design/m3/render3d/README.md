# Realistic 3D renders and the approved sample

Offline tools behind the look approved on 2026-12-25 (spec 5.2). Not part of the app or its build.

- `tracer.html`: a WebGL2 path tracer. `render({name, w, h, spp, scene, el, turn})` draws one frame
  (scene 0 the kadhai, scene 1 the tile) and posts it to `serve.py`, which saves it in `out/`.
  It loads `food.png` (convert `food.jpg`) and `height.png`.
- `serve.py`: the local server on port 8791.
- `spin.py`: joins 120 kadhai frames into a seamless loop video.
- `tiles.py`: joins the tile frames.
- `sample2.src.html` + `parts.html`: the ten screens; `build3.py` and `pack2.py` pack them, the
  media and the photos into `all-screens-sample.html` (gitignored: 12 MB).

The food texture comes from the chole photo Unsplash XCL-jHI4BTU (Nosh Caterers), recorded in
`app/assets/dishes/manifest.json`. Frames used by the app were rendered with:
kadhai `w:900,h:750,spp:72,el:.5,turn:i/120*2*PI`; tile `w:560,h:560,spp:200,scene:1,el:.12,turn:i/288*2*PI`.
