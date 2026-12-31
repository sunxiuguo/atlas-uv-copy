# Atlas UV Copy for Blender

Keep the texture atlas you've already authored. Convert simple, static material Mapping transforms into real mesh UV corners on a separate export copy, instead of re-unwrapping every card or resampling the atlas into a new texture.

This is particularly useful after converting shader-mapped hair curves to a mesh: multiple cards may select different atlas regions through material Mapping nodes. Some target formats or readers don't apply those shader transforms; storing the coordinates on the mesh makes them explicit.

![Actual synthetic Blender render comparison: original mapping, unbaked negative control, and baked UV copy.](native-render-demo.png)

## Install and use (local, no account)

1. Download the [official-format extension ZIP](packages/atlas_uv_copy-0.1.0.zip) ([SHA-256](packages/SHA256SUMS)). In Blender 4.3 or later, open **Edit → Preferences → Get Extensions → Install from Disk**, select the ZIP and enable **Atlas UV Copy** if it is not already enabled. This is a GitHub-hosted preview, not an approval or listing on extensions.blender.org. The [legacy single-file add-on](atlas_uv_copy.py) is still available; install **only one** of the two formats.
2. Finish converting the cards into a static mesh in your own workflow. Select **one** mesh in Object Mode, which should have one active/render UV layer and a used material slot for every material. Each material uses this supported chain:

   `Texture Coordinate (UV) or UV Map → POINT Mapping → flat Image Texture → Principled BSDF → Material Output`

3. Choose **Object → Make Atlas UV Export Copy**. The original remains untouched; the new object (ending `_AtlasUV`) is selected and contains copied mesh/material datablocks. Its image links still refer to the original atlas. Since the copy occupies the same position, you can temporarily hide the original in the Outliner to inspect it; the add-on does not hide or delete anything.
4. Export **selected objects only** via Blender's FBX exporter. If you want the existing saved texture embedded, select Path Mode **Copy** and enable **Embed Textures** in the exporter. The add-on never writes export files or image pixels itself. In the destination, verify the UV/alpha settings and appearance before replacing your previous assets.

For each polygon's material, Point mapping uses UV-origin scaling, then Z rotation, then translation (`T + Rz(S * uv)`). The texture atlas, face-to-material association, mesh geometry and original source UVs are not mutated. Adjacent faces can share a geometric vertex while retaining different UV corner coordinates. A single output UV channel avoids ambiguity over which channel a target importer uses.

## Scope of this preview

Supported: one already-converted static mesh, one real UV map, used data-linked material slots, planar static POINT transforms, one or more ordinary flat images with the same transform per material, direct colour/alpha and supported scalar/colour Principled inputs. Source images are shared by reference (not duplicated), so later manual edits to the image affect both source and copy.

The add-on refuses unsupported inputs before creating an export copy: modifiers or shape keys, mixed or multiple UV channels, instancer coordinates, arbitrary coordinate sources, animated or linked mapping inputs, non-planar or non-POINT mappings, normal/tangent mapping, procedural shader graphs, image sequences/UDIMs, per-image transform conflicts and unused material slots. This is not a generic shader baker, a hair generator, a curve converter or a replacement for material/normal-map setup. Assets with complex shaders should use a supported native texture bake or a dedicated exporter. A glTF reader that supports `KHR_texture_transform` may already preserve Mapping transforms; in that case you may not need this tool.

## Verified native test

Run on Blender 4.3.2:

```sh
PYTHONDONTWRITEBYTECODE=1 blender --background --factory-startup \
  --python-exit-code 7 --python test_native_blender.py
```

The native test generates a fictional 32×16 RGBA atlas and 12 synthetic cards with three per-material transforms, then exports/reimports FBX using Blender itself. Baseline FBX UVs match 0/48 expected transformed corners (48/48 raw source corners); the export copy matches 48/48 analytically expected transformed corners. A separate two-material shared-edge fixture preserves 8/8 corner UVs; the original source mesh/materials/atlas bytes remain unchanged, and the saved source PNG bytes are embedded unchanged in the candidate FBX. Fourteen unsupported cases verify that no new mesh/object/material datablocks are left on preflight rejection.

A separate native Cycles CPU render test uses a fictional palette atlas on six cards / three material groups and compares the actual output of the copy routine used by the operator to the original shader. All 98,304 RGBA channels match exactly; an unbaked control differs in 41,966 channels. Reproduce with `blender -b -t 2 --python-exit-code 9 --python test_visual_equivalence.py`. The render comparison above is generated from those synthetic tests, not an artist’s asset. The ZIP additionally passes Blender's official extension validator and was installed and enabled with Blender 4.3.2 in an isolated user repository. In a fresh Blender process, the installed extension registered its operator and exported/reimported the 12-card fixture (48/48 transformed UV corners, unchanged original and identical embedded texture bytes); removal was then verified in another fresh process. This is not a GUI interaction test or a third-party marketplace review.

The preview is tested on Linux Blender 4.3.2, **not** independently run by an outside artist or inside Marmoset Toolbag, Unity, Unreal or Windows/macOS Blender. Native FBX reimport proves corner coordinates, not matching appearance in every application. Confirm the actual target rendering and alpha behavior with your own existing asset. No telemetry, networking, automatic uploads or data collection.

If you try the preview with a supported material chain, please report the Blender version, target importer, expected vs. observed UVs or visible appearance, and any error via [Issues](https://github.com/sunxiuguo/atlas-uv-copy/issues). Do not upload private models or textures. AI-assisted source; native tests and limits are disclosed.

## Build the extension ZIP locally

The ZIP and legacy add-on use the same implementation. From this checkout, with Python 3.11+ and Blender 4.3+ installed:

```sh
python build_extension.py ./out
```

The script uses Blender's extension builder and validator, checks the four expected package files byte-for-byte, and refuses to overwrite an existing archive. No network, external dependencies or user preferences are needed for building. The downloadable ZIP is identified by its SHA-256; archive timestamps can differ across builds. The installed-extension smoke test (`test_installed_extension.py`) requires that the ZIP already be enabled in the default user extension repository of an isolated Blender profile.

## License

GNU GPL v3 or later. See `LICENSE`. All test content is generated by the included test code; no third-party textures or model assets are distributed.
