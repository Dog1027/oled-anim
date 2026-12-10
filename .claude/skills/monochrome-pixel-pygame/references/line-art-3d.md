# Line-art 3D on a 128x64 1-bit screen: design techniques

Read this before designing or reviewing a 3D scene. Everything here comes from what actually went wrong or right in this project's tests; the "why" matters more than the numbers, so adapt when a scene differs.

## Contents
1. Size: think in pixels, not model units
2. Modelling: you decide where lines appear
3. Camera and composition
4. Motion (frame-stepped playback)
5. Line hierarchy (the 2px outline)
6. Checking

## 1. Size: think in pixels, not model units

**Line–gap–line needs at least 3px.** Two parallel lines are only readable as two if at least 1px of black separates them. So any part with thickness (a rim, a handle tube, the edge of a sheet of paper) should project to either **≥3px** (clearly two lines) or **≤1px** (deliberately one line). The worst range is **1.5–2.5px**: as the object moves it flips between "one thick line" and "two lines", which reads as flicker. Decide per part which one you want.

**Scale conversion.** With the default camera (`focal` 118, `dist` 3.4) one model unit is about 35px on screen; the teacup (0.8 units tall) is about 28px. Decide how many pixels a detail should be, then work back to model size. If you change `focal`/`dist`, recompute: px ≈ units × focal / dist.

**Exaggerate proportions like an icon.** Thicker handles, thicker rims, bigger features. True-to-life proportions are almost always too fine at 64px tall.

**The 2px outline costs space outside the silhouette.** Holes and gaps between objects shrink by 1px per side. A handle hole narrower than about 4px will close up.

## 2. Modelling: you decide where lines appear

**Every profile kink sharper than `crease_deg` (50°) becomes a ring line.** Put kinks only where you want a line (rim lip, foot ring); use smooth curves elsewhere. Conversely, keep the facet angle (360° / segments) far below the threshold, or every polygon edge draws a line: 48 segments = 7.5° is safe.

**Rounding a feature smaller than a pixel doesn't remove its crease.** Neighbouring pixels land on facets far apart on a tiny curve, so their normals still differ sharply (a saucer rim rounded to ~1px still drew a line). Interior lines that touch the outline are removed automatically (`clear_near_outline=True` in `l3.render`), which handles most of these; otherwise make the feature bigger or flatten it.

**Avoid angles near the threshold.** A crease at ~45–55° pops in and out as the object turns. Make each crease clearly sharp or clearly smooth.

**Silhouette first.** If the filled silhouette alone isn't recognisable, interior lines won't save it. Check the silhouette before adding detail (`l3.rasterize(...)[1] > 0`).

**Symmetric objects: show orientation with real features first.** A plain spinning cup looks frozen, but a handle (or spout, or a bit of asymmetric geometry) is usually enough. Add a `material` pattern only when the object truly has no such feature and the rotation itself is the point — and keep it believable as decoration; outlined blocks on a teacup read as odd rectangles, and the user had them removed.

**Give every object a `priority`.** Boundary lines between objects go on the higher-priority side. "Nearer side" breaks into dashes wherever objects touch (cup foot on saucer), since their depths are nearly equal. A useful order: liquid > small attached parts (handles) > main object > what it sits on.

**Keep parallel edges apart in the model.** A liquid surface just under a rim merges with the rim into one thick band. Leave ≥3px between them in the camera views you'll use.

## 3. Camera and composition

**Use a 3/4 view with pitch 20–40°.** Exactly side-on flattens rims into one line on top of other lines; straight down stacks everything into concentric circles. Oblique views spread parts apart on screen.

**Fill the frame.** The main object should be about 40–55px tall. Empty space just makes details smaller.

**Stacked objects need a visible gap.** Looking down, the far edge of a lower object (a saucer) rises on screen, so an object hovering above it appears to touch it unless the gap is large. In the cup drop test the cup had to hover ~0.95 units above the saucer at pitch 23°. Pull the camera back (lower `focal`) for the wide part of a shot and push in (`focal`, `target`, `pitch` eased over 2–3s) once the action settles; the push-in also keeps the end alive.

**Separate objects on screen.** Overlapping outlines tangle. Place objects so they're either clearly apart or clearly one in front of the other.

**Avoid long near-horizontal (or near-vertical) lines.** A line a few degrees off horizontal becomes long stair-steps that slide along as it moves. Keep important straight edges either exactly axis-aligned or clearly diagonal.

**Mild perspective.** Strong perspective distorts badly at this resolution; `focal` ~118 at `dist` ~3.4 looks natural.

**Pitch is positive when looking down.** `Camera.matrix` handles the sign; a negative pitch looks up from below.

**`depth_jump` must exceed the depth step between neighbouring pixels on surfaces seen at a grazing angle** (default 0.3). Too small and a slanted liquid surface or tabletop turns entirely white.

## 4. Motion (frame-stepped playback)

**Physics in closed form.** Falls: `h = h0 - g s²/2` with `g` chosen so the fall takes the time you want. Bounces: loop over bounces with restitution `e` (launch speed `e^k·v`), subtracting each flight time. Rocking: `A·e^(-k s)·cos(ω s)`, pivoting on the edge that touches the ground (`l3.pivot_pose`, pivot on the side the object leans toward) so it never sinks into the surface. Splashes: per-drop `random.Random(seed + i)` for launch parameters, position from the launch time; use `l3.project` to place 2D drops at 3D positions. Speeds: a 0.95-unit fall over 0.7s lands at about 2px/frame.

**Aim for 1–3px of movement per frame.** Slower than ~1px/frame makes lines jump a pixel every few frames, irregularly — it looks stuttery. Faster than ~4–5px/frame looks like skipped frames when the user steps through. Ease-in/out ends are briefly slow and that's fine; a whole slow section is not.

**Keep still sections alive with a camera "breath".** For 3D, a slow ±0.5° camera sway is more natural than jittering lines: lines change subtly without looking broken. (For text, keep using line boil.)

**Make cause and effect one-directional** (pouring, falling, unfolding, steam rising) so reverse playback reads as time reversing.

## 5. Line hierarchy (the 2px outline)

1-bit has no grey and no colour, so line weight is the main way to show hierarchy. `l3.render` draws the outer silhouette 2px and interior lines 1px by default, so objects pop off the background.

- `outline_side="out"` (default): the second pixel grows into the background. Interior lines near the silhouette (a rim) stay separate. Cost: the silhouette grows 1px and small holes shrink.
- `outline_side="in"`: the silhouette size stays exact, but interior lines within 1px of the edge merge into a thick band. Use it only when an object must not grow (e.g. tight against another object or the screen edge).
- `outline_px=1` reproduces the old single-weight look.

## 6. Checking

**Look at true size.** These displays are tiny: a common 1.3" 128x64 OLED has an active area of 29.42 × 14.70 mm (~0.23 mm per pixel). Suggest `just sim <name> --real` (or pressing R in the sim): it shows the frame at that physical size using the monitor's DPI, with a 50 mm ruler to verify. On a typical monitor one OLED pixel is smaller than one screen pixel, so details that are clear in the 8× view may be invisible on the device.

**Compare parameters side by side.** When tuning camera angle, thresholds or proportions, render 3–4 options into one contact sheet image (rows = options, columns = a few timestamps) instead of changing one value at a time.

**Read the checker's spacing warnings.** It finds every spot where lines merge into a band ≥3px and marks the worst frames in red (`out/.check/<name>_spacing.png`). Typical causes: a handle's outline touching the body's outline, a crease running right beside the silhouette (e.g. a saucer's underside edge), or two parallel edges closer than 3px. Fix by moving the crease away, smoothing it out, or separating the parts in the model.

**On the contact sheet, look for:** dashed or broken lines (priority or crease threshold), edges merging into thick bands (spacing), lines popping between frames (angles near the threshold), and whether the motion direction is readable.

## Lessons from the teapot and letter scenes

- **The camera sits on the −z side** at yaw 0 (a point at z=−1 is nearer than z=+1; +x is screen-right). "Towards the camera" means −z: put front panels, closed flaps and the visible face of paper at negative z.
- **Pose matrices may scale.** `R = rot * s` or `np.diag([r, 1, r])` resizes an object without a new mesh: a unit disk becomes a tea surface whose radius follows the cup wall, and a whole pot or cup can be resized to fix proportions. Re-normalise direction vectors taken through a scaled `R`.
- **Edges that should meet must share exact coordinates.** A hinge 0.01 units off in z leaves a hairline of background that the outline turns into rows of small diamonds/"+" marks. Animate the offset so the parts coincide in the final pose.
- **Pieces of one sheet get equal priority** (envelope back and its open flap): no line is drawn between equal priorities, so the pair reads as one silhouette instead of a doubled hinge line.
- **Parallel edges need ≥3px between them,** including openings (envelope front edge vs flap fold). Closer than that, the two boundary lines form stair-step artifacts.
- **Marks on a surface: filter by `owner`, not by a depth tolerance.** Sheets stacked 0.01 apart (folded paper inside an envelope) are too close for depth eps; `plot(..., obj=obj, owner=PAPER)` draws only where that sheet is the visible surface. Also skip marks on a face turned away from the camera.
- **Ending on 2D text:** finish the camera exactly frontal and compute its focal/target so the sheet maps to known pixels, then place the 3D marks via the inverse mapping. The 3D placeholders and the 2D glyphs then line up exactly when the camera stops. Keep text rows clear of fold lines and the sheet edge.
- **Liquid streams:** emit a parcel every 1/120 s from the spout tip with velocity along the spout, and apply gravity only; the stream is the current positions of the parcels joined into a line. Print the landing point in cup-local units while tuning the pot position, and keep the spout tip clearly above the far rim *on screen* (pitch raises the far rim).

## Lessons from long continuous shots (one shot from 3 to 275 units away)

- **Camera moves across big scale changes:** interpolate `dist` in log space so the pull-back looks even, and define the shot as keyframes `(target, yaw, pitch, dist, focal, center)` blended with `phase`. A pan with a fixed camera position: compute `pos = target - dist * forward`, change yaw, then set `target = pos + dist * forward`. At yaw 0 the camera looks along +z; turning right means yaw decreases; pitch 90° with yaw −90° looks straight down with +x at the top of the screen.
- **Near plane:** the rasterizer drops triangles closer than `NEAR`; split long tubes and planes into segments so only a short piece disappears when the camera is close.
- **Far shots need a different outline:** the default 2px outward outline turns a 1px spoke into a 5px band. Switch to `outline_px=1, outline_side="in"` once the camera is far. Size thin structures for the far shot (about 1px of coverage), or their coverage breaks into dots.
- **Make parallel copies coincide:** two rims of a wheel only merge into one line if perspective is weak. Use a far camera with a long focal length (dist 275, focal 200).
- **No large ground planes:** seen at a grazing angle, every pixel trips the depth-jump rule and the plane renders solid white. Draw the ground as a `plot`ted line instead.
- **Foreground object over fine detail:** render twice. First the scene without the object (thin far-shot lines), then only the object with the normal outline. Its mask cuts out the detail behind it. Hide objects in a pass by giving them a zero pose matrix; degenerate triangles are not drawn.
- **Text that has to shrink with its paper:** while the camera is fixed, blit the 2D text. Once the camera moves, convert each white pixel back to a point on the paper (the inverse of the frontal mapping) and `plot` those points, so the text scales and moves with the sheet.
- **Reveal shots:** compare candidate angles side by side. From the side, the legs and rims of a structure cover the subject; from the front of the wheel, the hanging chair sits cleanly below the rim.

## Lessons from outdoor scenes and paging

- **Tiny offsets between touching parts become 2px gaps at shallow angles.** A hinge or shared edge that is off by 0.01–0.02 units projects to ~0.3px vertically, but along a nearly horizontal screen line that is a 2px run of background, and the outline traces it as a row of dots or "+" marks. Make touching edges coincide exactly whenever they are visible (snap the flap hinge to the back panel as soon as it starts opening; slope the envelope front so its bottom edge meets the back; drop the paper fold offset once the paper is past half-open).
- **A flat part seen edge-on is a 1–2px sliver and flickers.** For a short moment (a flap opening past the view direction) take it out of the 3D render and draw its projected outline as a 2D polygon.
- **Objects stuck in the ground:** `render(..., clip_y=0.0)` drops every pixel below world y = 0 (perspective-correct). No ground plane is needed and the cut becomes part of the outline.
- **Text on a sheet in 3D:** render the page as a 2D surface in top-view screen coordinates, turn its white pixels into points on the sheet and `plot` them with `owner=` the sheet's object id. The same path serves the top view (pixel-exact), the pull-back and page flips. Use 2×2 sub-samples only when the sheet is larger on screen than in the top view; when it is smaller, extra points only make strokes bold. Stop drawing text once the sheet is under ~70px wide — shrunken bitmap text turns into a white blob.
- **Page flip with the camera close to the paper:** a real 180° turn about the left edge nearly hits the lens (3× magnification) and leaves the frame at 90°. Squash the lift (`FLIP_RAISE`), turn only ~100°, and drop the text once the sheet is narrower than ~80%.
- **Flat things lying on the ground** need the camera close and looking down (≥25°) to read as a sheet; from far away at a grazing angle the outlines merge into a white bar.
- **Background drawn in 2D from 3D points** (horizon, waves, mountains, sun) goes on the canvas before the 3D blit; the render mask hides whatever is behind the objects.
