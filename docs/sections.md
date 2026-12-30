# Sections

A member's section is a shape with its sizes, from which Flexus works out every property it
uses, or a general section of typed-in properties. The shapes, their properties and the
catalogues of standard sizes are in `flexus.core.sections`; this page says what each shape
is, what is worked out and how, and what the catalogues hold.

## The section's axes

Each shape is drawn in its own axes: **y** across, to the right, and **z** up, the
origin at the centroid once the properties are worked out. A member's roll turns these axes
about its own x axis, as it always has: y is the member's local y and z its local z.

The *reference corner* is the bottom left of the box around the shape: the centroid's
distances from it (`yc`, `zc`) are what a drawing dimensions, as EN 10056-1's c for an angle.

## The shapes and their sizes

Sizes are in metres in the project (and shown in the dimension unit); a flange slope is in
percent. Optional sizes may be left out.

| Shape | Sizes | What it is |
| --- | --- | --- |
| `rectangle` | b, h | A solid rectangle, b along y and h along z. |
| `circle` | d | A solid circle. |
| `pipe` | d, t | A circular hollow section (CHS, round HSS, Pipe): outside diameter and wall. |
| `general` | A, Iy, Iz, J; cy, cz | Typed-in properties, with no outline. |
| `i` | h, b, tw, tf; r, b2, tf2, slope, r2 | An I or H, rolled or welded. |
| `channel` | h, b, tw, tf; r, r2, slope | A channel (U, C). |
| `tee` | h, b, tw, tf; r | A tee. |
| `angle` | h, b, t; r1, r2 | An equal or unequal angle (L). |
| `box` | h, b, t; ro, ri | A rectangular or square hollow section (RHS, SHS, HSS). |
| `outline` | rings | A custom outline: rings of corners, the first the outer boundary and the rest holes. |

```
  i                      channel             tee                angle          box
  ┌───── b ─────┐        ┌──── b ───┐        ┌──── b ────┐      │            ┌─── b ───┐
  └────┐   ┌────┘ tf     │  ┌───────┘ tf     └───┐   ┌───┘ tf   │ h          │ ┌─────┐ │
       │ tw│      h      │tw│        h           │tw │    h     │t           │ │     │ │ h
  ┌────┘   └────┐        │  └───────┐            │   │          └──────── b  │ └─────┘ │ t
  └───── b2 ────┘ tf2    └──────────┘            └───┘          heel         └─────────┘
```

- **I or H** (`i`): the bottom flange (b2 × tf2) on z = 0, the web (tw) up the middle and the
  top flange (b × tf) at the top, h deep overall. Root fillets r join web and flanges. Left
  out, b2 and tf2 are b and tf: a doubly symmetric I. A sloped flange (`slope`, as S shapes and
  IPN have) is tf thick halfway along its outstand, from the face of the web to the tip, as
  DIN 1025 and AISC measure it; r2 rounds the inside corner of its tip.
- **Channel**: the back of the web on y = 0, the flanges reaching b to +y. A sloped flange
  (UPN's 8 %, or 5 % from UPN 320) is tf thick at b / 2 from the back, as EN 10365 and DIN 1026
  measure it; root fillets r and toe radii r2.
- **Tee**: the flange (b × tf) on top, the stem (tw) down the middle to z = 0.
- **Angle**: the heel at the bottom left, the leg b along +y and the leg h along +z, both t
  thick; root radius r1 in the inside corner and toe radii r2 at the legs' inside tips.
- **Box**: b along y, h along z, wall t; outer corner radius ro and inner ri. Left out, they
  are EN 10210-2's for hot-finished sections, ro = 1.5 t and ri = t; with ro alone, ri is
  ro − t, as EN 10219-2 and AISC take them. The checks of members take larger ones for a box that
  is cold formed ([design-checks.md](design-checks.md)).
- **Custom outline**: `rings`, lists of [y, z] corners in metres (in the project file; the
  agent's tools take them in the dimension unit, as JSON). A ring that crosses itself or
  another, a hole outside the outer boundary and overlapping holes are refused. The Sections
  table shows it as "custom outline (n corners)"; it isn't typed in a box.

A section from a catalogue keeps its designation, its `size` ("IPE 300"), which the tables,
Properties and the Browser show. Changing any of its sizes makes it a section of those sizes:
the designation goes.

## What is worked out, and how

`properties(section, nu, rho)` gives a `SectionProperties`; `outline(section)` the rings to
draw, with the centroid at the origin.

**Exactly from the outline.** The outline is made of straight lines and circular arcs (the
fillets, toe radii and rounded corners). Green's theorem turns each integral over the area
into one around the boundary, which is exact along a line and, by Gauss–Legendre quadrature
with twelve points along each arc of at most 90°, exact to round-off along an arc. So: the
area A; the centroid; the second moments Iy (∫ z² dA) and Iz (∫ y² dA) and the product Iyz
about the centroid; the principal axes; and the extreme fibres in any direction, the arcs'
own extremes included, for the elastic moduli and the solver's cy and cz. The rectangle,
circle, pipe and box use closed forms that are those integrals exactly (the tests check
them against the integrals).

**Plastic moduli** come from the outline too: the polyline that `outline` gives (its arcs as
chords, the corners between their ends pushed out so that its area is the section's to
round-off), cut by the equal-area axis, found exactly (the area on one side of a cut is
quadratic in the cut's place between corners), then ∫ |distance| dA. They agree with
EN 10365's closed forms for a rolled I to 0.002 %.

**Principal axes.** u is the major axis, at alpha degrees from y (towards z), where the
product of inertia isn't 0; for a section symmetric about y or z alpha is 0 and u, v are y,
z. The properties give Iy, Iz and Iyz, Iu and Iv (and I1, I2), alpha, the elastic moduli
about y and z (Wel_y = Iy / the largest |z|) and about u and v (Wel_u = Iu / cz), the plastic
moduli about the equal-area axes parallel to y, z, u and v, and the radii of gyration.

**Torsion, warping, shear centre**, by the formulas the steel tables use (each formula's
source is in `flexus.core.sections.formulas`):

- I, H and tee: AISC Design Guide 9's torsion constant, from El Darwish and Johnston (1965):
  the flanges as plates with free edges, the web between them and a term for each junction.
  The two standards' tables take the junction coefficient differently, and each catalogue
  size follows its own: EN 10365's sizes match their tables to 0.5 % with α = (t/t1)(0.15 +
  0.10 r/t1), AISC's W shapes theirs to 0.5 % with El Darwish and Johnston's fitted α. A
  section typed in takes EN's. The warping constant is thin-walled theory's,
  hs² I1 I2 / (I1 + I2) (Iz (h − tf)² / 4 for a doubly symmetric I), and a tee's Design Guide
  9's.
- Channel: the same plates with an L-shaped junction; the warping constant and the shear
  centre by Vlasov's thin-walled theory along the middle lines, the flanges as thick as they
  are at each point, so that a sloped flange's thinner tip warps less, as EN's UPN tables
  have it (with parallel flanges this is AISC's Cw and eo).
- Angle: thin-walled theory without the fillets, It = (h + b − t) t³ / 3, and Design Guide 9's
  Iw; the shear centre where the legs' middles meet.
- Box: EN 10210-2's Bredt formula with the corners, which AISC's J for HSS is too; the
  thin-walled closed section's small warping constant (0 for a square).
- Rectangle, circle and pipe: as the solver always had them (J by Roark's formula for the
  rectangle, 2I for the circle and pipe).

**Shear areas**, for shear deformation (they matter only for members with Shear on): the
rectangle, circle and pipe keep Cowper's coefficients, which depend on Poisson's ratio; the
I, channel and tee take EN 1993-1-1 6.2.6's along the web (A − 2 b tf + (tw + 2r) tf for a
rolled I) and the flanges' share across it; the box A h / (b + h) and A b / (b + h); the angle
each leg's area, b t and h t, as AISC takes them, turned to the principal axes.

**A custom outline** has no formulas: its torsion and warping constants, shear centre and
shear areas are worked out on a mesh of linear triangles, made with `scipy.spatial.Delaunay`
from points along the rings and a grid inside, a sixth of the mean wall thickness
(2 A / perimeter) apart, keeping the triangles whose centroids are in the material. The
Prandtl stress function gives a lower bound on It and the warping function an upper one; It
is their mean, within 1 % of the closed forms (a rectangle, a pipe, a welded I) and, for a
rolled I, 2 % below the tables' formula, which overstates it. The warping function gives the
shear centre (Trefftz's) and Iw, and two more solves the shear areas, exact for Poisson's ratio
0 (a rectangle's 5/6 A). A few thousand points, about 0.1 s.

**Mass** per length, when a density is given: ρ A.

The properties of all the catalogues' 832 sizes take about 0.4 s, and are kept once worked
out.

## The catalogues

`flexus.core.sections.catalogues` holds each standard size's designation, shape and
dimensions, typed in from the standards' tables, and nothing else: Flexus works out every
property itself, and `tests/test_section_catalogues.py` checks them against the published
values in `tests/data/sections`.

| Standard | Families | Sizes |
| --- | --- | --- |
| EN 10365 | IPE 80–600, HEA, HEB and HEM 100–1000, UPN 50–400, UPE 80–400 | 122 |
| EN 10056-1 | Equal angles L 20x20x3 – L 250x250x35, unequal L 30x20x3 – L 200x150x15 | 90 |
| EN 10210-2 | Hot-finished CHS (21.3 – 508 mm), RHS (50x30 – 400x200) and SHS (40 – 400), the common sizes | 189 |
| AISC Manual, 16th edition | W shapes (W4 – W44, 191), rectangular and square HSS (174), round HSS (24), Pipe Std, XS and XXS (42) | 431 |

Designations are written as the standards write them: "IPE 300", "HEB 200", "UPN 200",
"L 100x100x10", "CHS 168.3x8", "RHS 200x100x8", "SHS 100x100x5", "W14x22", "HSS8x4x1/4",
"HSS6.625x0.280", "Pipe 4 Std". `find("IPE 3")` gives the sizes whose designations start
with what was typed, case and spaces ignored (also "HE 200 B" for HEB 200); `lookup("IPE
300")` gives its SectionDef. AISC's HSS and Pipe take the design wall thickness, 0.93 times the
nominal, and HSS corners of 2t outside and t inside, as AISC's tables are worked out.

Not in the catalogues: AISC S, C, MC and L shapes, and WT, whose root and toe radii (AISC's
k distances) and, for S, C and MC, where the sloped flanges' thickness is measured, couldn't
be typed in reliably; IPE A and IPE O, HL, HD and the heavier W40 and W14 sizes; EN 10219
cold-formed hollow sections; fractional HSS sizes (HSS5-1/2x5-1/2) and round HSS but those of
pipe sizes. A section of any of these can still be built from its dimensions.

The checks: every rolled size's area and mass within 1 % of its table (allowing for the
table's rounding: "0.18" is anything from 0.175 to 0.185); sample sizes of each family, small,
middle and large, for Iy, Iz, Wel and Wpl within 1 % and It and Iw within 3 % (5 % for UPN's
sloped flanges); EN 10056-1's tan α for unequal angles; and for the sizes their designations
dimension (CHS, RHS, SHS, HSS, Pipe), their standards' own formula for the area.

## Principal axes in the analysis

A member of a section whose principal axes are at an angle to y and z, an angle or a custom
outline, is analysed about its principal axes: the solver turns its section by roll + alpha,
so the member's local y and z are u and v, its second moments Iu and Iv. Its forces and
moments, diagrams and stresses are about those axes; Properties names them Vu, Vv, Mu and Mv,
and the Member forces table says which members' y and z are principal axes. A member load in
member axes is in those axes too. The member stays on its centroid line, as lattice towers are
analysed: the shear centre's offset isn't modelled. For every other shape alpha is 0, and a
member's roll means what it always has. `Project.member_axes` gives the analysis's axes and
`Project.section_axes` the section's own, turned by the roll alone, as it is drawn.

## The Section dialog

The desktop app's section calculator. It opens from the Sections table's add button (or Insert),
**New section…** on the Browser's right-click on Sections, **Edit section…** on a section's (or a
double-click on it), and **Edit section…** in Properties. The ribbon's Model ▸ Section still
shows the New form in Properties, which is where a general section's properties are typed.

- **From catalogue:** EN or AISC, a family, and its sizes, each with its depth × width (mm, or
  inches for AISC) and mass per length. Typing in the search jumps to the first size that
  starts with it; it hides nothing. The name is the size's designation until you type your own.
- **A shape:** its dimensions, in the project's dimension unit; optional ones may be left
  empty. The name is filled from them as the standards write it ("L 100 × 100 × 10") until you
  type your own. A shape picked right after a catalogue size of that shape starts from its
  dimensions.
- **Custom outline:** one "y, z" pair to a line, a blank line starting a hole. **Read DXF…**
  takes a drawing's closed polylines, the largest as the outer boundary and the rest as holes,
  in the drawing's unit (or the dimension unit if it names none). It needs the files extra.

The drawing is to scale, with the dimensions, the centroid, the y and z axes, the principal
axes u and v where they are at an angle, and the shear centre S where it isn't at the centroid.
Under it are the properties in the project's units: radii of gyration in the areas' length unit
(cm beside cm²), mass per length for steel at 7850 kg/m³, angles to three figures and other
shapes to four. A dimension that can't make a section says why; the drawing keeps the last good
one, greyed, and Add is off. **Add section**, or **Update section** for one being edited, is one
step that Undo takes back, refused for the reasons a typed edit is, such as a name already in
use. A general section opens with nothing chosen: choosing a size or shape replaces its typed
properties.

Properties shows a selected member's or section's drawing with its A, Iy and Iz (Iu and Iv
where the principal axes are at an angle); a general section has no drawing and says
"Typed-in properties".

## Members drawn as solids

The 3D view's tools have **Lines | Solid** (Ctrl+L, kept from one session to the next). Solid
draws each member as the solid its section makes, at true size: the section's outline, in its
own y and z, turned by the member's roll alone (`Project.section_axes`), set along the member
from end to end and closed by a cap at each end, so a tube or a box shows its walls. Arcs are
drawn coarser than the dialog draws them, in chords of 30° and a circle in 24, with their
corners pushed out so the solid still has the section's area; flat sides are shaded flat and
arcs round, and the outline round each end and the sharp corners along each member are drawn
as thin dark lines, as the design's renders draw them. The whole model is one mesh, in the
look's member colour. A click on a solid selects its member, the one in front where solids
overlap; the selected member is drawn in the accent colour, outlined, and the one under the
pointer tinted with it. Over a result both keep the result's colours and are only outlined, so
that no member's colour is mistaken for a stress. A general section has no outline: it is drawn as a square of its area,
and the status bar says so once.

Over the results, each member's outline stands at every point the line view samples along the
deflected member, turned square to the line's tangent there, so the solid bends as the line
does, and the deflected shape, modes and buckling shapes play on it as they do on the lines.
Results ▸ Stress is then **Normal stress**: at each point of the surface,

    σ = N/A + My·v/Iy − Mz·u/Iz

from the static results' N, My and Mz at that point's station, positive in tension, with (u, v)
the point's place in the section's principal axes, about which the analysis takes My, Mz, Iy and
Iz (y and z themselves for every section but an angle or a custom outline at an angle). It is
drawn on the deflected shape, exaggerated as the study card's Deformation says (×1 draws it at
true size, as the SolidStress board does), in a colour scale that runs from blue in compression
through grey at 0 to red in tension, symmetric about 0 and ending at a round number at or above
the largest stress either way; the legend says Tension at the top and Compression at the foot. A
general section's square has no stress, so it is grey. Results that an edit has made out of date
stay as they were, on the sections they were solved with. With nothing selected, Properties lists the static study's Max
tension and Max compression, the normal stress at every corner of each section's outline (drawn
finely) and every station of its diagrams, Max displacement, and the members the stresses are
in. In Lines, Stress is the peak extreme-fibre stress of each element, as before.

What the solids don't draw:

- **Twist.** A section is turned with the line's tangent, not about the member's own axis: the
  torsion a mode or a load gives a member isn't drawn, nor warping.
- **The shear centre's offset.** Each member is drawn, as it is analysed, on its centroid line.
- **Stations between the line view's points.** The solid bends in the same straight pieces as
  the line, and its colours are blended between them.
- **Very large models.** A model whose solids would take more than a million triangles stays
  as lines, and the status bar says so: "Too many members to draw as solids (12 400): drawing
  lines." Measured off screen on a laptop's integrated graphics, the footbridge and the tower
  switch in about 25 ms, a grid of 12 400 IPE members (1.1 million triangles) in 0.5 s, and a
  mode of 0.9 million triangles plays at about 24 frames a second. A result has as many
  stations along each member as the line view draws, about nine, so it reaches the limit with
  fewer members than the model does.

## In the project file

Version 4 of the project file saves each section's shape and sizes, a custom outline's rings
as lists of [y, z] pairs, and a catalogue size's `size`. Earlier files open as they always
did.
