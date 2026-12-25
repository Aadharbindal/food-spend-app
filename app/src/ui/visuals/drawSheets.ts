import {
  BlendMode,
  FilterMode,
  MipmapMode,
  Skia,
  TileMode,
  VertexMode,
  type SkCanvas,
  type SkColor,
  type SkPicture,
} from '@shopify/react-native-skia';

import type { PaperPicture } from './paperAtlas';
import { buildMesh, type Sheet, type View } from './paperMesh';
import { sheetsAt, type PaperMoment, type PaperScene } from './paperScenes';

/** Draws the sheets of a paper scene as one lit mesh, textured from the scene's one picture. */
export function drawSheets(canvas: SkCanvas, sheets: Sheet[], view: View, picture: PaperPicture) {
  'worklet';
  const mesh = buildMesh(sheets, view, picture.atlas);
  if (mesh.indices.length === 0) return;
  // Skia reads plain [r, g, b, a] arrays too; its types only name the Float32Array.
  const vertices = Skia.MakeVertices(
    VertexMode.Triangles,
    mesh.positions,
    mesh.uvs,
    mesh.colors as unknown as SkColor[],
    mesh.indices,
  );
  const paint = Skia.Paint();
  const shader = picture.image.makeShaderOptions(
    TileMode.Clamp,
    TileMode.Clamp,
    FilterMode.Linear,
    MipmapMode.Linear,
  );
  paint.setShader(shader);
  canvas.drawVertices(vertices, BlendMode.Modulate, paint);
  vertices.dispose();
  paint.dispose();
  shader.dispose();
}

/** One moment of a paper scene as a picture the size of the canvas (dp). */
export function recordPaper(
  scene: PaperScene,
  moment: PaperMoment,
  view: View,
  picture: PaperPicture,
): SkPicture {
  'worklet';
  const recorder = Skia.PictureRecorder();
  const canvas = recorder.beginRecording(Skia.XYWHRect(0, 0, view.width, view.height));
  drawSheets(canvas, sheetsAt(scene, moment), view, picture);
  const result = recorder.finishRecordingAsPicture();
  recorder.dispose();
  return result;
}
